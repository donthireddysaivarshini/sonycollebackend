from django.contrib import admin
from .models import Cart, CartItem, StockReservation


# Cart and StockReservation admin registrations removed to keep the operational admin interface simple.
# The underlying inventory hold and 15-minute reservation engine remains fully active in the backend models and services.


