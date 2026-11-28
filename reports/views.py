from django.core.files.base import ContentFile
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.models import Order
from .services import (
    generate_invoice_pdf,
    generate_combined_invoices_pdf,
    get_or_create_invoice_for_order,
)


class OrderInvoiceDownloadView(APIView):
    """
    Download Order Invoice PDF for an order.
    GET /api/orders/<order_number>/invoice/
    Allows customer ownership or store staff access.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, order_number):
        if request.user.is_staff:
            order = get_object_or_404(Order, order_number=order_number)
        else:
            order = get_object_or_404(Order, order_number=order_number, user=request.user)

        # Invoices can be downloaded once order is confirmed/paid or COD placed
        if order.payment_status not in ('Paid', 'Pending') and order.order_status == 'Cancelled':
            return Response(
                {'error': "Invoices are not available for cancelled orders."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        invoice = get_or_create_invoice_for_order(order)
        # Always generate fresh PDF with latest formatting, images and currency symbols
        pdf_bytes = generate_invoice_pdf(order)
        if invoice:
            try:
                invoice.pdf_file.save(f"invoice_{order.order_number}.pdf", ContentFile(pdf_bytes), save=True)
            except Exception:
                pass

        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        filename = f"order_invoice_{order.order_number}.pdf"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response['X-Invoice-Number'] = invoice.invoice_number if invoice else f"INV-{order.order_number}"
        return response


class BulkOrderInvoiceDownloadView(APIView):
    """
    Download a single combined PDF invoice containing multiple selected orders.
    POST /api/orders/bulk-invoice/
    Requires admin privileges (is_staff).
    Accepts JSON body: {"order_numbers": ["SFK-...", "SFK-..."]}
    Or GET query parameters: ?order_numbers=SFK-1,SFK-2
    """

    permission_classes = [IsAdminUser]

    def post(self, request):
        order_numbers = request.data.get('order_numbers', [])
        if not order_numbers or not isinstance(order_numbers, list):
            return Response(
                {'error': "Please provide a non-empty list of 'order_numbers'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        orders = list(Order.objects.filter(order_number__in=order_numbers).prefetch_related('items'))
        if not orders:
            return Response(
                {'error': "No matching orders found for the provided order numbers."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Maintain requested selection ordering
        order_map = {o.order_number: o for o in orders}
        ordered_list = [order_map[num] for num in order_numbers if num in order_map]

        pdf_bytes, eligible_numbers, skipped = generate_combined_invoices_pdf(ordered_list)
        if not pdf_bytes or not eligible_numbers:
            return Response(
                {
                    'error': "None of the selected orders are eligible for invoicing (unpaid or cancelled orders cannot be invoiced).",
                    'skipped': skipped,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        filename = f"combined_invoices_{timestamp}_{len(eligible_numbers)}_orders.pdf"

        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response['X-Eligible-Orders-Count'] = str(len(eligible_numbers))
        response['X-Skipped-Orders-Count'] = str(len(skipped))
        return response

    def get(self, request):
        raw = request.GET.get('order_numbers', '')
        numbers = [n.strip() for n in raw.split(',') if n.strip()]
        request.data = {'order_numbers': numbers}
        return self.post(request)
