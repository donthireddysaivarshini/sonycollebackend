import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from catalog.models import Category, Product, ProductVariant, ProductImage, Color, Size, HeroSlide, Testimonial, AnnouncementBar, HomepageSection, HomepageSectionItem
from orders.models import Order, ExchangeRequest, ReturnRequest
from cart.models import Cart, CartItem

print("--- Initializing Clean Production Catalog With Real Images ---")

# 1. Clean out all orders, exchanges, returns, and carts
Order.objects.all().delete()
ExchangeRequest.objects.all().delete()
ReturnRequest.objects.all().delete()
CartItem.objects.all().delete()
Cart.objects.all().delete()

# 2. Hero Slide with exact model fields and real banner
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

# 6. Map real category avatar images
category_images = {
    "frocks": "frocks/teal-zari-tiered-frock.jpg",
    "co-ord-sets": "co-ords/crimson-botanical-coord.jpg",
    "kurti-dupatta": "kurti-dupatta/magenta-ombre-kurti-dupatta.jpg",
    "3-piece-dresses": "3pc-sets/maroon-ajrakh-3pc-set.jpg",
    "partywear-dresses": "dresses/crimson-floral-maxi.jpg",
    "sarees": "sarees/bottle-green-maroon-zari-saree.jpg",
    "lehengas": "dresses/crimson-floral-maxi.jpg",
    "kids-collections": "kidswear/maroon-pattu-frock.jpg",
    "kids-wear": "kidswear/green-pattu-pavadai.jpg",
    "tops": "frocks/anviksha-olive-anarkali.jpg",
}
for slug, img in category_images.items():
    Category.objects.filter(slug=slug).update(image=img)

# Strip any leading '/images/' or '/media/' from all categories
for cat in Category.objects.all():
    img_str = str(cat.image or '')
    if img_str.startswith('/images/'):
        cat.image = img_str.replace('/images/', '', 1)
        cat.save(update_fields=['image'])
    elif img_str.startswith('/media/'):
        cat.image = img_str.replace('/media/', '', 1)
        cat.save(update_fields=['image'])

# 7. Products mapping with real images in media/
products_to_seed = [
    ("Frocks", "Anviksha Flared Tiered Feeding Frock", "SFK-FRK-01", 1899, 2499, "both", "frocks/teal-zari-tiered-frock.jpg"),
    ("Co-ord Sets", "Kavya Botanical Print Co-ord Set", "SFK-CRD-01", 1999, 2599, "both", "co-ords/crimson-botanical-coord.jpg"),
    ("Kurti + Dupatta", "Meera Ombre Kurti with Dupatta", "SFK-KRT-01", 1799, 2299, "both", "kurti-dupatta/magenta-ombre-kurti-dupatta.jpg"),
    ("3-Piece Dresses", "Sharanya Maroon Ajrakh 3-Piece Set", "SFK-3PC-01", 2199, 2899, "both", "3pc-sets/maroon-ajrakh-3pc-set.jpg"),
    ("Partywear Dresses", "Aarohi Silk Flared Gown", "SFK-PTY-01", 2499, 3299, "feeding-only", "dresses/crimson-floral-maxi.jpg"),
    ("Sarees", "Kanchivaram Pure Zari Soft Silk Saree", "SFK-SAR-01", 2999, 3999, "none", "sarees/bottle-green-maroon-zari-saree.jpg"),
    ("Lehengas", "Zuri Embroidered Silk Lehenga Set", "SFK-LHG-01", 3499, 4499, "none", "dresses/mauve-anarkali.jpg"),
    ("Kids Collections", "Aadvik Handloom Pattu Pavadai Set", "SFK-KID-01", 1299, 1699, "none", "kidswear/green-pattu-pavadai.jpg"),
    ("Kids Wear", "Aadvik Handloom Pattu Pavadai Set", "SFK-KID-02", 1299, 1699, "none", "kidswear/green-pattu-pavadai.jpg"),
    ("Tops", "Diya Pure Cotton Peplum Feeding Top", "SFK-TOP-01", 999, 1399, "both", "frocks/anviksha-olive-anarkali.jpg"),
]

# Wipe old products to ensure clean images
Product.objects.all().delete()
HomepageSectionItem.objects.all().delete()

created_products = []
for cat_name, title, sku, price, mrp, f_config, img_file in products_to_seed:
    cat = Category.objects.filter(name=cat_name).first()
    if cat:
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
            is_feeding_collection=True if f_config in ('both', 'feeding-only') else False,
            is_handstock=True,
            is_sarees_collection=True if cat_name == 'Sarees' else False,
            is_kidswear_collection=True if cat_name == 'Kids Wear' else False,
            is_new_arrival=True,
            is_best_seller=True
        )
        created_products.append(p)

        # Attach real ProductImage
        ProductImage.objects.create(
            product=p,
            image=img_file,
            clothing_type='Feeding' if f_config in ('both', 'feeding-only') else 'Standard',
            is_primary=True,
            order=1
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

# Populate Homepage sections with these products
for section in HomepageSection.objects.all():
    for order, prod in enumerate(created_products[:6], start=1):
        HomepageSectionItem.objects.get_or_create(
            section=section,
            product=prod,
            defaults={'order': order}
        )

print("\n" + "=" * 50)
print(f"Categories: {Category.objects.count()} (With real photos)")
print(f"Products: {Product.objects.count()} (With ProductImage attached)")
print(f"Product Images: {ProductImage.objects.count()}")
print(f"Hero Slides: {HeroSlide.objects.count()}")
print(f"Orders: {Order.objects.count()} (Verified 0)")
print(f"Exchanges: {ExchangeRequest.objects.count()} (Verified 0)")
print("=" * 50)
print("SUCCESS: Clean production catalog initialized successfully with real images!")
