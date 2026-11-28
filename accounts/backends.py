from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model
from django.db.models import Q

User = get_user_model()


class PhoneOrEmailBackend(ModelBackend):
    """
    Authenticates against either Phone Number or Email address with password.
    Supports phone-first registration while maintaining backward compatibility with email users.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username:
            username = kwargs.get('phone') or kwargs.get('email')
        if not username:
            return None

        identifier = str(username).strip()
        # Clean phone if digits-only
        phone_digits = ''.join(c for c in identifier if c.isdigit())
        if len(phone_digits) >= 10:
            clean_phone = phone_digits[-10:]
        else:
            clean_phone = identifier

        user = User.objects.filter(
            Q(phone=clean_phone) | Q(phone=identifier) | Q(email__iexact=identifier)
        ).first()

        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
