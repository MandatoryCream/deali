from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from api.models import Product, SiteSetting, User


class StaffAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise ValidationError("Esta cuenta no tiene acceso al panel de administración.")


class RegistrationForm(forms.Form):
    email = forms.EmailField(label="Correo electrónico", max_length=254)
    password = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput,
        min_length=8,
    )
    confirm_password = forms.CharField(
        label="Repite tu contraseña",
        widget=forms.PasswordInput,
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Ese correo ya tiene una cuenta.")
        return email

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        if password and password != cleaned.get("confirm_password"):
            self.add_error("confirm_password", "Las contraseñas no coinciden.")
        if password:
            try:
                validate_password(password)
            except ValidationError as exc:
                self.add_error("password", exc)
        return cleaned


class AdminSetupForm(forms.Form):
    email = forms.EmailField(label="Correo electrónico", max_length=254)
    password = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput,
        min_length=8,
    )
    confirm_password = forms.CharField(
        label="Repite tu contraseña",
        widget=forms.PasswordInput,
    )
    setup_token = forms.CharField(
        label="Token temporal de configuración",
        widget=forms.PasswordInput,
    )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        if password and password != cleaned.get("confirm_password"):
            self.add_error("confirm_password", "Las contraseñas no coinciden.")
        if password and cleaned.get("email"):
            try:
                validate_password(password, user=User(email=cleaned["email"]))
            except ValidationError as exc:
                self.add_error("password", exc)
        return cleaned


class ProductAdminForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["name", "normal_price", "offer_price", "category", "is_active"]


class SiteSettingForm(forms.ModelForm):
    class Meta:
        model = SiteSetting
        fields = ["minimum_discount"]
        widgets = {
            "minimum_discount": forms.NumberInput(
                attrs={"min": 40, "max": 50, "step": 1}
            )
        }

    def clean_minimum_discount(self):
        value = self.cleaned_data["minimum_discount"]
        if not 40 <= value <= 50:
            raise forms.ValidationError("El umbral debe estar entre 40 % y 50 %.")
        return value
