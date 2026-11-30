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
    # Frocks
    ("Frocks", "Anviksha Flared Tiered Feeding Frock", "SFK-FRK-01", 1899, 2499, "both", "frocks/teal-zari-tiered-frock.jpg", True, True, False, False),
    ("Frocks", "Terracotta Tiered Pure Cotton Frock", "SFK-FRK-02", 1799, 2299, "both", "frocks/terracotta-tiered-frock.jpg", True, True, False, False),
    ("Frocks", "Ruby Floral Handblock Tiered Frock", "SFK-FRK-03", 1999, 2599, "both", "dresses/ruby-floral-frock.jpg", True, True, False, False),

    # Co-ord Sets
    ("Co-ord Sets", "Kavya Botanical Print Co-ord Set", "SFK-CRD-01", 1999, 2599, "both", "co-ords/crimson-botanical-coord.jpg", True, True, False, False),
    ("Co-ord Sets", "Wine Floral Comfort Cotton Co-ord Set", "SFK-CRD-02", 1899, 2399, "both", "co-ords/wine-floral-coord.jpg", True, True, False, False),

    # Kurti + Dupatta
    ("Kurti + Dupatta", "Meera Ombre Kurti with Dupatta", "SFK-KRT-01", 1799, 2299, "both", "kurti-dupatta/magenta-ombre-kurti-dupatta.jpg", True, True, False, False),
    ("Kurti + Dupatta", "Navy Zari Woven Kurti with Silk Dupatta", "SFK-KRT-02", 1899, 2499, "both", "kurti-dupatta/navy-zari-kurti-dupatta.jpg", True, True, False, False),

    # 3-Piece Dresses
    ("3-Piece Dresses", "Sharanya Maroon Ajrakh 3-Piece Set", "SFK-3PC-01", 2199, 2899, "both", "3pc-sets/maroon-ajrakh-3pc-set.jpg", True, True, False, False),
    ("3-Piece Dresses", "Indigo Handblock Print 3-Piece Ensemble", "SFK-3PC-02", 2299, 2999, "both", "3pc-sets/indigo-blockprint-3pc-set.jpg", True, True, False, False),

    # Partywear Dresses
    ("Partywear Dresses", "Aarohi Flared Mulberry Silk Gown", "SFK-PTY-01", 2499, 3299, "feeding-only", "dresses/crimson-floral-maxi.jpg", True, True, False, False),
    ("Partywear Dresses", "Lavender Pastel Zari Work Gown", "SFK-PTY-02", 2399, 3099, "both", "dresses/lavender-feeding-frock.jpg", True, True, False, False),
    ("Partywear Dresses", "Rust Kalamkari Printed Ethnic Dress", "SFK-PTY-03", 2199, 2799, "both", "dresses/rust-kalamkari-frock.jpg", True, True, False, False),

    # Sarees
    ("Sarees", "Kanchivaram Pure Zari Soft Silk Saree", "SFK-SAR-01", 2999, 3999, "none", "sarees/bottle-green-maroon-zari-saree.jpg", False, True, True, False),
    ("Sarees", "Crimson & Magenta Butti Banarasi Saree", "SFK-SAR-02", 3199, 4199, "none", "sarees/crimson-magenta-butti-saree.jpg", False, True, True, False),
    ("Sarees", "Emerald Checked Kanchivaram Silk Saree", "SFK-SAR-03", 2899, 3799, "none", "sarees/emerald-checked-kanchivaram-saree.jpg", False, True, True, False),
    ("Sarees", "Rose Mauve Handloom Kanjeevaram Saree", "SFK-SAR-04", 3399, 4499, "none", "sarees/rose-mauve-kanjeevaram-saree.jpg", False, True, True, False),
    ("Sarees", "Royal Violet Traditional Paithani Saree", "SFK-SAR-05", 3599, 4699, "none", "sarees/royal-violet-paithani-saree.jpg", False, True, True, False),

    # Lehengas
    ("Lehengas", "Zuri Mauve Embroidered Flared Lehenga Set", "SFK-LHG-01", 3499, 4499, "none", "dresses/mauve-anarkali.jpg", False, True, False, False),
    ("Lehengas", "Maroon Ajrakh Heritage Festive Lehenga", "SFK-LHG-02", 3699, 4899, "none", "dresses/maroon-anarkali.jpg", False, True, False, False),

    # Kids Collections
    ("Kids Collections", "Aadvik Handloom Green Pattu Pavadai Set", "SFK-KID-01", 1299, 1699, "none", "kidswear/green-pattu-pavadai.jpg", False, True, False, True),
    ("Kids Collections", "Golden Organza Festive Gown for Girls", "SFK-KID-02", 1399, 1799, "none", "kidswear/golden-organza-gown.jpg", False, True, False, True),
    ("Kids Collections", "Maroon Traditional Pattu Frock", "SFK-KID-03", 1199, 1599, "none", "kidswear/maroon-pattu-frock.jpg", False, True, False, True),
    ("Kids Collections", "Peacock Silk Traditional Pavadai", "SFK-KID-04", 1499, 1899, "none", "kidswear/peacock-silk-frock.jpg", False, True, False, True),
]

# Wipe old products to ensure clean images
Product.objects.all().delete()
HomepageSectionItem.objects.all().delete()

created_products = []
for cat_name, title, sku, price, mrp, f_config, img_file, is_feed, is_hand, is_sar, is_kid in products_to_seed:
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
            description=f"Premium quality handcrafted {cat_name.lower()} tailored for comfort and elegance. Made with breathable fine fabric and durable stitching.",
            fabric="Pure Breathable Cotton",
            is_active=True,
            is_feeding_collection=is_feed,
            is_handstock=is_hand,
            is_sarees_collection=is_sar,
            is_kidswear_collection=is_kid,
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

# Populate Homepage sections with matching products
for section in HomepageSection.objects.all():
    matching_prods = created_products
    if section.section_type == 'feeding_collection':
        matching_prods = [p for p in created_products if p.is_feeding_collection]
    elif section.section_type == 'handstock':
        matching_prods = [p for p in created_products if p.is_handstock]
    elif section.section_type == 'sarees':
        matching_prods = [p for p in created_products if p.is_sarees_collection]
    elif section.section_type == 'kids_wear':
        matching_prods = [p for p in created_products if p.is_kidswear_collection]

    for order, prod in enumerate(matching_prods[:8], start=1):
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
