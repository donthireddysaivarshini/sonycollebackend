import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import SavedAddress
from catalog.models import ProductVariant, SiteConfig
from cart.models import Cart, CartItem, StockReservation
from .models import Order, OrderItem, ReturnRequest, ExchangeRequest, Coupon, generate_order_number
from .serializers import (
    OrderCreateSerializer,
    OrderSerializer,
    ReturnRequestSerializer,
    ReturnRequestCreateSerializer,
    ExchangeRequestSerializer,
    ExchangeRequestCreateSerializer,
)

logger = logging.getLogger(__name__)


class OrderListView(generics.ListAPIView):
    """
    Retrieve customer order history.
    GET /api/orders/
    Aligns with Section 4.1 of docs/backend/05_API_CONTRACT.md.
    """

    permission_classes = [IsAuthenticated]
    serializer_class = OrderSerializer
    pagination_class = None

    def get_queryset(self):
        qs = (
            Order.objects.filter(user=self.request.user)
            .prefetch_related('items')
            .order_by('-created_at')
        )
        include_pending = self.request.query_params.get('include_pending', 'false').lower() == 'true'
        if not include_pending:
            qs = qs.exclude(order_status='Payment_Pending', payment_status='Pending')
        return qs


class OrderDetailView(generics.RetrieveAPIView):
    """
    Retrieve single order by its public secure order_number (e.g., SFK-2611-KJ7M).
    GET /api/orders/<order_number>/
    """

    permission_classes = [IsAuthenticated]
    serializer_class = OrderSerializer
    lookup_field = 'order_number'

    def get_queryset(self):
        return (
            Order.objects.filter(user=self.request.user)
            .prefetch_related('items')
        )


class OrderCancelView(APIView):
    """
    Cancel a pending or processing customer order prior to warehouse dispatch.
    POST /api/orders/<order_number>/cancel/
    Enforces atomic inventory restoration and automated gateway refund dispatch.
    Aligns with Section 4.2 of docs/backend/05_API_CONTRACT.md.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, order_number):
        if not request.user.is_staff:
            return Response(
                {'error': "Customer-facing order cancellation is disabled under Sony Collections boutique policy. Damaged items reported within 7 days with continuous unboxing video qualify for guaranteed exchange."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from payments.models import RefundRecord
        from payments.razorpay_client import dispatch_razorpay_refund

        order = get_object_or_404(Order, order_number=order_number, user=request.user)

        if not order.is_cancellable:
            return Response(
                {'error': "This order has already shipped and can no longer be cancelled."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(id=order.id)
            if not locked_order.is_cancellable:
                return Response(
                    {'error': "This order has already shipped and can no longer be cancelled."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 1. Paid order cancellation: restore physical stock atomically & trigger refund
            is_paid = str(locked_order.payment_status).strip().lower() in ('paid', 'completed')
            if is_paid:
                for item in locked_order.items.select_related('variant'):
                    if item.variant_id:
                        ProductVariant.objects.filter(id=item.variant_id).update(
                            stock=F('stock') + item.quantity
                        )

                # Dispatch automated Razorpay refund
                if locked_order.razorpay_payment_id:
                    idempotency_key = f"refund-cancel-{locked_order.order_number}"
                    try:
                        refund_res = dispatch_razorpay_refund(
                            payment_id=locked_order.razorpay_payment_id,
                            amount_paise=int(locked_order.total_amount * 100),
                            idempotency_key=idempotency_key,
                            reason="Customer cancelled prior to shipment",
                        )
                        RefundRecord.objects.create(
                            order=locked_order,
                            idempotency_key=idempotency_key,
                            amount=locked_order.total_amount,
                            razorpay_refund_id=refund_res.get('id'),
                            reason="Customer cancelled prior to shipment",
                            status=RefundRecord.STATUS_PROCESSED,
                        )
                        locked_order.payment_status = 'Refunded'
                    except Exception as e:
                        RefundRecord.objects.create(
                            order=locked_order,
                            idempotency_key=idempotency_key,
                            amount=locked_order.total_amount,
                            reason="Customer cancelled prior to shipment",
                            status=RefundRecord.STATUS_FAILED_RETRYABLE,
                            error_message=str(e),
                        )
                        locked_order.payment_status = 'Refunded'
                else:
                    locked_order.payment_status = 'Refunded'

            # 2. Pending order cancellation: release active transient stock holds
            else:
                active_reservations = StockReservation.objects.filter(
                    order_number=locked_order.order_number,
                    status=StockReservation.STATUS_ACTIVE,
                )
                for res in active_reservations:
                    res.release()

            locked_order.order_status = 'Cancelled'
            locked_order.save(update_fields=['order_status', 'payment_status', 'updated_at'])

        return Response(
            {
                'message': "Order cancelled successfully." + (" Automated Razorpay refund has been initiated." if locked_order.payment_status == 'Refunded' else ""),
                'order_status': locked_order.order_status,
                'payment_status': locked_order.payment_status,
                'order_number': locked_order.order_number,
            },
            status=status.HTTP_200_OK,
        )


class OrderCreateView(APIView):
    """
    Create a new customer order from cart or explicit item payload.
    Captures immutable snapshots of product name, variant, and pricing.
    POST /api/orders/
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data

        user = request.user

        # Resolve delivery address
        address_id = validated_data.get('address_id')
        address_obj = validated_data.get('address')

        if address_id:
            saved_addr = get_object_or_404(SavedAddress, id=address_id, user=user)
            first_name = saved_addr.recipient_name.split()[0] if saved_addr.recipient_name else user.first_name
            last_name = " ".join(saved_addr.recipient_name.split()[1:]) if saved_addr.recipient_name and len(saved_addr.recipient_name.split()) > 1 else user.last_name
            phone = saved_addr.phone
            shipping_address = saved_addr.address_line1
            apartment = saved_addr.address_line2
            landmark = saved_addr.landmark or ''
            city = saved_addr.city
            state = saved_addr.state
            zip_code = saved_addr.pincode
        else:
            full_name = address_obj.get('fullName') or address_obj.get('full_name') or user.get_full_name()
            first_name = full_name.split()[0] if full_name else user.first_name
            last_name = " ".join(full_name.split()[1:]) if full_name and len(full_name.split()) > 1 else user.last_name
            phone = address_obj.get('phone', user.phone or '')
            shipping_address = address_obj.get('houseFlat') or address_obj.get('house_flat') or address_obj.get('address', '')
            apartment = address_obj.get('streetArea') or address_obj.get('street_area') or address_obj.get('apartment', '')
            landmark = address_obj.get('landmark', '')
            city = address_obj.get('city', '')
            state = address_obj.get('state', '')
            zip_code = address_obj.get('pincode') or address_obj.get('zip_code', '')

        # Resolve items
        items_payload = validated_data.get('items')
        resolved_items = []
        user_cart = None

        if items_payload:
            for itm in items_payload:
                variant = get_object_or_404(
                    ProductVariant.objects.select_related('product', 'color', 'size'),
                    id=itm['variant_id'],
                )
                if not variant.product.is_active or variant.available_stock < itm['quantity']:
                    return Response(
                        {'error': f"Only {variant.available_stock} unit(s) available for {variant.sku}."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                resolved_items.append({'variant': variant, 'quantity': itm['quantity']})
        else:
            user_cart = Cart.objects.filter(user=user).first()
            if not user_cart or not user_cart.items.exists():
                return Response({'error': "Cart is empty."}, status=status.HTTP_400_BAD_REQUEST)

            for cart_item in user_cart.items.select_related('variant', 'variant__product', 'variant__color', 'variant__size'):
                variant = cart_item.variant
                if not variant.product.is_active or variant.available_stock < cart_item.quantity:
                    return Response(
                        {'error': f"Only {variant.available_stock} unit(s) available for {variant.sku}."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                resolved_items.append({'variant': variant, 'quantity': cart_item.quantity})

        subtotal = sum((entry['variant'].final_price * entry['quantity'] for entry in resolved_items), Decimal('0.00'))
        shipping_fee = Decimal('0.00')
        discount = Decimal('0.00')
        total_amount = subtotal + shipping_fee - discount

        with transaction.atomic():
            order = Order.objects.create(
                user=user,
                first_name=first_name,
                last_name=last_name,
                phone=phone,
                email=(request.data.get('email') or user.email or '').strip(),
                shipping_address=shipping_address,
                apartment=apartment,
                landmark=landmark,
                city=city,
                state=state,
                zip_code=zip_code,
                subtotal=subtotal,
                discount=discount,
                shipping_fee=shipping_fee,
                total_amount=total_amount,
                payment_method=validated_data.get('payment_method', 'razorpay'),
                payment_status='Pending',
                order_status='Ordered',
            )

            # Create snapshot OrderItem rows
            for entry in resolved_items:
                v = entry['variant']
                q = entry['quantity']
                first_img = v.product.images.first()
                img_url = first_img.image if first_img else ''

                prod_sku = (
                    v.product.sku_prefix.strip()
                    if (v.product and getattr(v.product, 'sku_prefix', None))
                    else v.sku
                )

                OrderItem.objects.create(
                    order=order,
                    product=v.product,
                    variant=v,
                    product_name=v.product.title,
                    product_sku=prod_sku,
                    product_image=img_url,
                    clothing_type=v.clothing_type,
                    color=v.color.name,
                    size=v.size.name,
                    unit_price=v.final_price,
                    quantity=q,
                    line_total=v.final_price * q,
                )

            # Clear cart if order originated from user's active cart
            if user_cart:
                user_cart.clear()

        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)


class CouponValidateView(APIView):
    """
    Validate coupon or exchange store credit code against cart subtotal.
    POST /api/orders/coupons/validate/
    Aligns with Shruthis reference architecture and standard boutique checkout practice.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        code = request.data.get('code', '').strip().upper()
        if not code:
            return Response({'error': 'Coupon or exchange code is required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            order_total = Decimal(str(request.data.get('order_total', 0)))
        except Exception:
            return Response({'error': 'Invalid order subtotal provided.'}, status=status.HTTP_400_BAD_REQUEST)

        coupon = Coupon.objects.filter(code=code).first()
        if not coupon:
            return Response({'error': 'Invalid coupon or exchange code.'}, status=status.HTTP_404_NOT_FOUND)

        is_valid, msg = coupon.is_valid_for(order_total)
        if not is_valid:
            return Response({'error': msg}, status=status.HTTP_400_BAD_REQUEST)

        discount = coupon.calculate_discount(order_total)
        type_str = f"{coupon.value:.0f}% off" if coupon.discount_type == 'percentage' else f"₹{coupon.value:.0f} off"
        category_name = "Exchange store credit" if coupon.is_exchange_code else "Coupon"

        return Response({
            'valid': True,
            'code': coupon.code,
            'discount': float(discount),
            'discount_type': coupon.discount_type,
            'value': float(coupon.value),
            'is_exchange_code': coupon.is_exchange_code,
            'message': f"{category_name} {coupon.code} applied! ({type_str} - You save ₹{discount:.0f})",
        }, status=status.HTTP_200_OK)


class OrderCheckoutView(APIView):
    """
    Initiate checkout: validates inventory, locks variants, establishes 15m StockReservation,
    creates Order & OrderItem snapshots, and initializes Razorpay online order.
    POST /api/orders/checkout/
    Aligns with Section 3.2 of docs/backend/05_API_CONTRACT.md.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from django.conf import settings
        from payments.models import PaymentTransaction
        from payments.razorpay_client import create_razorpay_order

        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data

        user = request.user
        payment_method = validated_data.get('payment_method', 'razorpay')

        # Check COD policy
        if payment_method == 'cod' and not getattr(settings, 'COD_ENABLED', False):
            return Response(
                {'error': "Cash on Delivery is currently disabled pending policy confirmation."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Resolve delivery address
        address_id_raw = validated_data.get('address_id')
        address_obj = validated_data.get('address')
        saved_addr = None

        if address_id_raw:
            try:
                aid = int(address_id_raw)
                saved_addr = SavedAddress.objects.filter(id=aid, user=user).first()
            except (ValueError, TypeError):
                saved_addr = None

        if saved_addr:
            recipient = saved_addr.recipient_name or user.get_full_name() or 'Customer'
            parts = recipient.split()
            first_name = parts[0]
            last_name = " ".join(parts[1:]) if len(parts) > 1 else ''
            phone = saved_addr.phone or user.phone or ''
            shipping_address = saved_addr.address_line1
            apartment = saved_addr.address_line2 or ''
            landmark = saved_addr.landmark or ''
            city = saved_addr.city
            state = saved_addr.state
            zip_code = saved_addr.pincode
        elif address_obj:
            full_name = address_obj.get('fullName') or address_obj.get('full_name') or address_obj.get('recipient_name') or user.get_full_name() or 'Customer'
            parts = full_name.split()
            first_name = parts[0]
            last_name = " ".join(parts[1:]) if len(parts) > 1 else ''
            phone = address_obj.get('phone') or user.phone or ''
            shipping_address = address_obj.get('houseFlat') or address_obj.get('house_flat') or address_obj.get('shipping_address') or address_obj.get('address_line1', '')
            apartment = address_obj.get('streetArea') or address_obj.get('street_area') or address_obj.get('apartment') or address_obj.get('address_line2', '')
            landmark = address_obj.get('landmark', '')
            city = address_obj.get('city', '')
            state = address_obj.get('state', '')
            zip_code = address_obj.get('pincode') or address_obj.get('zip_code', '')
        else:
            return Response({'error': "Please provide a valid delivery address."}, status=status.HTTP_400_BAD_REQUEST)

        # Resolve items
        items_payload = validated_data.get('items')
        resolved_items = []
        user_cart = None

        if items_payload:
            for itm in items_payload:
                variant = None
                raw_vid = itm.get('variant_id')
                sku = str(itm.get('sku') or '').strip()
                pid = itm.get('product_id')
                pslug = str(itm.get('product_slug') or '').strip()
                ptitle = str(itm.get('product_title') or '').strip()
                ctype = str(itm.get('clothing_type') or '').strip()
                color_name = str(itm.get('color') or '').strip()
                size_name = str(itm.get('size') or '').strip()

                # 1. By numeric variant_id
                if raw_vid:
                    try:
                        vid = int(raw_vid)
                        variant = ProductVariant.objects.select_related('product', 'color', 'size').filter(id=vid).first()
                    except (ValueError, TypeError):
                        pass

                # 2. By SKU exact match
                if not variant and sku:
                    variant = ProductVariant.objects.select_related('product', 'color', 'size').filter(sku__iexact=sku).first()

                # 3. If raw_vid was a string SKU from static fallback
                if not variant and raw_vid and isinstance(raw_vid, str):
                    variant = ProductVariant.objects.select_related('product', 'color', 'size').filter(sku__iexact=raw_vid).first()

                # 4. Partial SKU match (case-insensitive)
                if not variant and sku:
                    variant = ProductVariant.objects.select_related('product', 'color', 'size').filter(sku__icontains=sku).first()

                # 5. Semantic lookup: Product + Clothing Type + Color + Size
                if not variant:
                    qs = ProductVariant.objects.select_related('product', 'color', 'size')
                    if pslug:
                        qs = qs.filter(product__slug=pslug)
                    elif ptitle:
                        qs = qs.filter(product__title__icontains=ptitle)
                    elif pid:
                        try:
                            qs = qs.filter(product_id=int(pid))
                        except (ValueError, TypeError):
                            pass

                    if ctype:
                        clean_type = 'Feeding' if 'feeding' in ctype.lower() and 'non' not in ctype.lower() else ('Non-Feeding' if 'non' in ctype.lower() else ctype)
                        qs_type = qs.filter(clothing_type__iexact=clean_type)
                        if qs_type.exists():
                            qs = qs_type

                    if color_name:
                        qs_color = qs.filter(color__name__icontains=color_name)
                        if qs_color.exists():
                            qs = qs_color

                    if size_name:
                        qs_size = qs.filter(size__name__iexact=size_name)
                        if qs_size.exists():
                            qs = qs_size

                    variant = qs.first()

                # 6. Fallback to any active variant of that product
                if not variant and (pslug or ptitle or pid):
                    p_qs = ProductVariant.objects.select_related('product', 'color', 'size')
                    if pslug:
                        p_qs = p_qs.filter(product__slug=pslug)
                    elif ptitle:
                        p_qs = p_qs.filter(product__title__icontains=ptitle)
                    elif pid:
                        try:
                            p_qs = p_qs.filter(product_id=int(pid))
                        except (ValueError, TypeError):
                            pass
                    variant = p_qs.filter(stock__gt=0).first() or p_qs.first()

                if not variant:
                    return Response({'error': f"Product variant '{sku or raw_vid or ptitle}' not found in inventory."}, status=status.HTTP_400_BAD_REQUEST)

                resolved_items.append({'variant': variant, 'quantity': itm['quantity']})
        else:
            user_cart = Cart.objects.filter(user=user).first()
            if not user_cart or not user_cart.items.exists():
                return Response({'error': "Cart is empty."}, status=status.HTTP_400_BAD_REQUEST)

            for cart_item in user_cart.items.select_related('variant', 'variant__product', 'variant__color', 'variant__size'):
                resolved_items.append({'variant': cart_item.variant, 'quantity': cart_item.quantity})

        subtotal = sum((entry['variant'].final_price * entry['quantity'] for entry in resolved_items), Decimal('0.00'))
        payment_method = 'razorpay'

        site_config = SiteConfig.get_solo()
        free_threshold = site_config.free_shipping_threshold if site_config.free_shipping_threshold is not None else Decimal('1499.00')
        base_shipping = site_config.shipping_fee if site_config.shipping_fee is not None else Decimal('99.00')
        shipping_fee = Decimal('0.00') if subtotal >= free_threshold else base_shipping
        discount = Decimal('0.00')
        coupon_code = validated_data.get('coupon_code', '').strip().upper()
        valid_coupon = None

        if coupon_code:
            try:
                coupon = Coupon.objects.filter(code=coupon_code).first()
                if not coupon:
                    return Response({'error': 'Invalid coupon or exchange code.'}, status=status.HTTP_400_BAD_REQUEST)
                is_valid, msg = coupon.is_valid_for(subtotal)
                if not is_valid:
                    return Response({'error': msg}, status=status.HTTP_400_BAD_REQUEST)
                discount = coupon.calculate_discount(subtotal)
                valid_coupon = coupon
            except Exception:
                return Response({'error': 'Invalid coupon or exchange code.'}, status=status.HTTP_400_BAD_REQUEST)

        total_amount = max(Decimal('0.00'), subtotal + shipping_fee - discount)

        with transaction.atomic():
            # Validate available stock under row lock
            for entry in resolved_items:
                v = ProductVariant.objects.select_for_update().get(id=entry['variant'].id)
                q = entry['quantity']
                if not v.product.is_active:
                    return Response({'error': f"Product '{v.product.title}' is currently unavailable."}, status=status.HTTP_400_BAD_REQUEST)
                if v.available_stock < q:
                    return Response(
                        {'error': f"Only {v.available_stock} item(s) available for selected variant: {v.product.title} ({v.clothing_type}, {v.color.name}, {v.size.name})."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                entry['variant'] = v

            if valid_coupon:
                Coupon.objects.filter(id=valid_coupon.id).update(uses_count=F('uses_count') + 1)

            first_variant = resolved_items[0]['variant'] if resolved_items else None
            # Extract product SKU code (e.g. SFK-PTY-27) from product or variant
            if first_variant and getattr(first_variant, 'product', None) and getattr(first_variant.product, 'sku_prefix', None):
                lead_sku = first_variant.product.sku_prefix.strip()
            elif first_variant and getattr(first_variant, 'sku', None):
                lead_sku = first_variant.sku.strip()
            else:
                lead_sku = 'SFK'
            custom_order_number = generate_order_number(prefix_sku=lead_sku)

            order = Order.objects.create(
                order_number=custom_order_number,
                user=user,
                first_name=first_name,
                last_name=last_name,
                phone=phone,
                email=(request.data.get('email') or user.email or '').strip(),
                shipping_address=shipping_address,
                apartment=apartment,
                landmark=landmark,
                city=city,
                state=state,
                zip_code=zip_code,
                subtotal=subtotal,
                discount=discount,
                coupon_code=valid_coupon.code if valid_coupon else '',
                shipping_fee=shipping_fee,
                total_amount=total_amount,
                payment_method=payment_method,
                payment_status='Pending',
                order_status='Payment_Pending',
            )

            # Create immutable OrderItem snapshots
            for entry in resolved_items:
                v = entry['variant']
                q = entry['quantity']
                first_img = v.product.images.first()
                img_url = first_img.image if first_img else ''

                prod_sku = (
                    v.product.sku_prefix.strip()
                    if (v.product and getattr(v.product, 'sku_prefix', None))
                    else v.sku
                )

                OrderItem.objects.create(
                    order=order,
                    product=v.product,
                    variant=v,
                    product_name=v.product.title,
                    product_sku=prod_sku,
                    product_image=img_url,
                    clothing_type=v.clothing_type,
                    color=v.color.name,
                    size=v.size.name,
                    unit_price=v.final_price,
                    quantity=q,
                    line_total=v.final_price * q,
                )

            # Note: User's cart is preserved here so if payment modal is closed or fails, items are not lost.
            # Cart is atomically cleared strictly upon verified payment capture in process_payment_capture!

            # Handle Online Razorpay checkout
            if payment_method == 'razorpay':
                created_reservations = []
                for entry in resolved_items:
                    res = StockReservation.create_reservation(
                        variant=entry['variant'],
                        quantity=entry['quantity'],
                        user=user,
                        order_number=order.order_number,
                        ttl_minutes=15,
                    )
                    res.order = order
                    res.save(update_fields=['order'])
                    created_reservations.append(res)

                amount_paise = int(total_amount * 100)
                try:
                    rzp_order = create_razorpay_order(amount_paise=amount_paise, receipt=order.order_number)
                except Exception as e:
                    logger.error(f"Razorpay order initialization failed: {e}")
                    transaction.set_rollback(True)
                    return Response(
                        {
                            'error': f'Razorpay API authentication failed ({e}). Please check that RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env are active in your Razorpay Dashboard.',
                            'detail': str(e)
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )
                rzp_order_id = rzp_order['id']

                order.razorpay_order_id = rzp_order_id
                order.save(update_fields=['razorpay_order_id', 'updated_at'])

                PaymentTransaction.objects.create(
                    order=order,
                    gateway='razorpay',
                    gateway_order_id=rzp_order_id,
                    amount=total_amount,
                    status=PaymentTransaction.STATUS_INITIATED,
                    raw_response=rzp_order,
                )

                expires_at_iso = created_reservations[0].expires_at.isoformat() if created_reservations else ''

                return Response(
                    {
                        'order_id': order.id,
                        'order_number': order.order_number,
                        'payment_method': 'razorpay',
                        'razorpay_order_id': rzp_order_id,
                        'amount': amount_paise,
                        'currency': 'INR',
                        'key': getattr(settings, 'RAZORPAY_KEY_ID', 'rzp_test_placeholder_key'),
                        'reservation_expires_at': expires_at_iso,
                    },
                    status=status.HTTP_201_CREATED,
                )

            # Strictly reject COD — Sony Collections policy is 100% online prepaid via Razorpay
            return Response(
                {'error': 'Cash on Delivery is not supported. All orders must be prepaid securely via Razorpay.'},
                status=status.HTTP_400_BAD_REQUEST,
            )


class CustomerReturnListView(generics.ListAPIView):
    """
    Retrieve customer's global return request history.
    GET /api/orders/returns/
    """

    permission_classes = [IsAuthenticated]
    serializer_class = ReturnRequestSerializer
    pagination_class = None

    def get_queryset(self):
        return (
            ReturnRequest.objects.filter(user=self.request.user)
            .select_related('order', 'item')
            .order_by('-created_at')
        )


class CustomerExchangeListView(generics.ListAPIView):
    """
    Retrieve customer's global exchange request history.
    GET /api/orders/exchanges/
    """

    permission_classes = [IsAuthenticated]
    serializer_class = ExchangeRequestSerializer
    pagination_class = None

    def get_queryset(self):
        return (
            ExchangeRequest.objects.filter(user=self.request.user)
            .select_related(
                'order',
                'item',
                'replacement_variant',
                'replacement_variant__color',
                'replacement_variant__size',
            )
            .order_by('-created_at')
        )


class OrderReturnRequestView(APIView):
    """
    Submit or list return requests for a specific delivered order.
    POST /api/orders/<order_number>/returns/
    GET  /api/orders/<order_number>/returns/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, order_number):
        order = get_object_or_404(Order, order_number=order_number, user=request.user)
        returns = order.return_requests.select_related('item').order_by('-created_at')
        serializer = ReturnRequestSerializer(returns, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, order_number):
        from django.utils import timezone

        order = get_object_or_404(Order, order_number=order_number, user=request.user)

        # 1. Fulfilment State Check: Must be Delivered
        if order.order_status != 'Delivered':
            return Response(
                {'error': "Returns can only be requested for orders that have been delivered."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 2. Configurable Policy Window Check
        site_config = SiteConfig.get_solo()
        if site_config.return_window_days is not None:
            window_days = site_config.return_window_days
            delta = timezone.now() - order.updated_at
            if delta.days > window_days:
                return Response(
                    {'error': f"Return window of {window_days} day(s) has expired for this order."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # 3. Payload Validation
        serializer = ReturnRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        item_id = serializer.validated_data['item_id']
        item = get_object_or_404(OrderItem, id=item_id, order=order)

        # 4. Idempotency & Duplicate Guards
        if ReturnRequest.objects.filter(
            item=item,
            status__in=[
                ReturnRequest.STATUS_REQUESTED,
                ReturnRequest.STATUS_APPROVED,
                ReturnRequest.STATUS_ITEM_RECEIVED,
                ReturnRequest.STATUS_REFUNDED,
            ],
        ).exists():
            return Response(
                {'error': "An active return request already exists for this line item."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if ExchangeRequest.objects.filter(
            item=item,
            status__in=[
                ExchangeRequest.STATUS_REQUESTED,
                ExchangeRequest.STATUS_APPROVED,
                ExchangeRequest.STATUS_DISPATCHED,
            ],
        ).exists():
            return Response(
                {'error': "An active exchange request already exists for this line item."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 5. Create Return Request
        return_req = ReturnRequest.objects.create(
            order=order,
            item=item,
            user=request.user,
            reason=serializer.validated_data['reason'],
            customer_notes=serializer.validated_data.get('customer_notes', ''),
        )

        return Response(
            ReturnRequestSerializer(return_req).data,
            status=status.HTTP_201_CREATED,
        )


class OrderExchangeRequestView(APIView):
    """
    Submit or list exchange requests for a specific delivered order.
    POST /api/orders/<order_number>/exchanges/
    GET  /api/orders/<order_number>/exchanges/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, order_number):
        order = get_object_or_404(Order, order_number=order_number, user=request.user)
        exchanges = order.exchange_requests.select_related(
            'item',
            'replacement_variant',
            'replacement_variant__color',
            'replacement_variant__size',
        ).order_by('-created_at')
        serializer = ExchangeRequestSerializer(exchanges, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, order_number):
        from django.utils import timezone

        order = get_object_or_404(Order, order_number=order_number, user=request.user)

        # 1. Fulfilment State Check: Must be Delivered
        if order.order_status != 'Delivered':
            return Response(
                {'error': "Exchanges can only be requested for orders that have been delivered."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 2. Configurable Policy Window Check
        site_config = SiteConfig.get_solo()
        if site_config.exchange_window_days is not None:
            window_days = site_config.exchange_window_days
            delta = timezone.now() - order.updated_at
            if delta.days > window_days:
                return Response(
                    {'error': f"Exchange window of {window_days} day(s) has expired for this order."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # 3. Payload Validation
        serializer = ExchangeRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        item_id = serializer.validated_data['item_id']
        item = get_object_or_404(OrderItem, id=item_id, order=order)

        # Proof photo/video is strictly mandatory for damaged product exchange
        proof_file = request.FILES.get('proof_file')
        if not proof_file and not request.data.get('proof_file'):
            return Response(
                {'error': "A photo or unboxing video showing the damaged product is required to submit an exchange request."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        replacement_variant_id = serializer.validated_data.get('replacement_variant_id')
        replacement_variant = None
        if replacement_variant_id:
            replacement_variant = ProductVariant.objects.filter(id=replacement_variant_id).first()

        # 4. Duplicate Guards
        if ExchangeRequest.objects.filter(
            item=item,
            status__in=[
                ExchangeRequest.STATUS_REQUESTED,
                ExchangeRequest.STATUS_APPROVED,
                ExchangeRequest.STATUS_DISPATCHED,
            ],
        ).exists():
            return Response(
                {'error': "An active exchange request already exists for this line item."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 5. Create Exchange Request
        exchange_req = ExchangeRequest.objects.create(
            order=order,
            item=item,
            user=request.user,
            replacement_variant=replacement_variant,
            reason=serializer.validated_data.get('reason', 'damaged'),
            other_reason=serializer.validated_data.get('other_reason', ''),
            proof_file=proof_file,
            customer_notes=serializer.validated_data.get('customer_notes', ''),
        )

        return Response(
            ExchangeRequestSerializer(exchange_req, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )



