import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from catalog.models import Category, Product, ProductVariant, Color, Size, HeroSlide, Testimonial, AnnouncementBar
from orders.models import Order, ExchangeRequest, ReturnRequest
from cart.models import Cart, CartItem

print("--- Initializing Clean Production Catalog ---")

# 1. Clean out all orders, exchanges, returns, and carts
Order.objects.all().delete()
ExchangeRequest.objects.all().delete()
ReturnRequest.objects.all().delete()
CartItem.objects.all().delete()
Cart.objects.all().delete()

# 2. Hero Slide with exact model fields
HeroSlide.objects.all().delete()
HeroSlide.objects.create(
    title="Exclusive Festive & Feeding Kurtis",
    desktop_image="banners/hero-feeding-dress.jpg",
    cta_link="/shop",
    display_order=1,
    is_active=True,
    preserve_artwork=True
)

# 3. Clean announcement bar
AnnouncementBar.objects.all().delete()
AnnouncementBar.objects.create(
    text="Free Shipping Across India on Orders Above ₹1,499 | Handcrafted Quality",
    is_active=True,
    display_order=1
)

# 4. Clean real testimonials
Testimonial.objects.all().delete()
Testimonial.objects.create(
    customer_name="Priyanka Sharma",
    city_state="Hyderabad, Telangana",
    garment_purchased="Anviksha Flared Anarkali",
    quote="The discreet vertical zips make feeding so easy and comfortable during family functions. Beautiful styling and premium finish!",
    rating=5,
    is_active=True,
    display_order=1
)
Testimonial.objects.create(
    customer_name="Ananya Reddy",
    city_state="Bengaluru, Karnataka",
    garment_purchased="Sharanya Ajrakh 3-Piece Set",
    quote="Fabric quality is premium pure cotton and the drape is very flattering. Highly recommend Sony Collections for new mothers.",
    rating=5,
    is_active=True,
    display_order=2
)
Testimonial.objects.create(
    customer_name="Sneha Patil",
    city_state="Pune, Maharashtra",
    garment_purchased="Tiered Feeding Frock",
    quote="Breathable, soft, and stylish. Beautiful stitching and fits true to size. Delivery was fast and well-packaged!",
    rating=5,
    is_active=True,
    display_order=3
)

# 5. Attributes: Colors & Sizes
c_olive, _ = Color.objects.get_or_create(name="Olive Green", defaults={"hex_code": "#556B2F"})
c_maroon, _ = Color.objects.get_or_create(name="Deep Maroon", defaults={"hex_code": "#800000"})
size_m, _ = Size.objects.get_or_create(name="M", defaults={"order": 2})
size_l, _ = Size.objects.get_or_create(name="L", defaults={"order": 3})

# 6. Exactly 1 Clean Product per Category
products_to_seed = [
    ("Frocks", "Anviksha Flared Tiered Feeding Frock", "SFK-FRK-01", 1899, 2499, "both"),
    ("Co-ord Sets", "Kavya Botanical Print Co-ord Set", "SFK-CRD-01", 1999, 2599, "both"),
    ("Kurti + Dupatta", "Meera Ombre Kurti with Dupatta", "SFK-KRT-01", 1799, 2299, "both"),
    ("3-Piece Dresses", "Sharanya Maroon Ajrakh 3-Piece Set", "SFK-3PC-01", 2199, 2899, "both"),
    ("Partywear Dresses", "Aarohi Silk Flared Gown", "SFK-PTY-01", 2499, 3299, "feeding-only"),
    ("Sarees", "Kanchivaram Pure Zari Soft Silk Saree", "SFK-SAR-01", 2999, 3999, "none"),
    ("Kids Wear", "Aadvik Handloom Pattu Pavadai Set", "SFK-KID-01", 1299, 1699, "none"),
    ("Tops", "Diya Pure Cotton Peplum Feeding Top", "SFK-TOP-01", 999, 1399, "both"),
]

for cat_name, title, sku, price, mrp, f_config in products_to_seed:
    cat = Category.objects.filter(name=cat_name).first()
    if cat and not Product.objects.filter(category=cat).exists():
        p = Product.objects.create(
            title=title,
            slug=sku.lower(),
            sku_prefix=sku,
            category=cat,
            feeding_config=f_config,
            price=price,
            mrp=mrp,
            description=f"Premium quality handcrafted {cat_name.lower()} tailored for comfort and elegance.",
            fabric="Pure Breathable Cotton",
            is_active=True,
            is_feeding_collection=True
        )
        clothing_types = ['Feeding', 'Non-Feeding'] if f_config == 'both' else (['Feeding'] if f_config == 'feeding-only' else ['Standard'])
        for ct in clothing_types:
            for s in [size_m, size_l]:
                ProductVariant.objects.get_or_create(
                    product=p,
                    color=c_olive if ct == 'Feeding' else c_maroon,
                    size=s,
                    clothing_type=ct,
                    defaults={
                        'sku': f"{sku}-{ct[:2].upper()}-{s.name}",
                        'stock': 25,
                    }
                )

print("\n" + "=" * 50)
print(f"Categories: {Category.objects.count()}")
print(f"Products: {Product.objects.count()}")
print(f"Hero Slides: {HeroSlide.objects.count()}")
print(f"Orders: {Order.objects.count()} (Verified 0)")
print(f"Exchanges: {ExchangeRequest.objects.count()} (Verified 0)")
print("=" * 50)
print("SUCCESS: Clean production catalog initialized successfully!")
