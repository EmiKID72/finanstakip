import os
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from finance.services import ensure_demo_user_seeded


class Command(BaseCommand):
    help = 'Seeds the database with the demo user, realistic 6-month Turkish finance data, and live DB admin panel user.'

    def handle(self, *args, **options):
        user = ensure_demo_user_seeded()

        # Ensure Django Admin DB viewer account is ready for live table inspection (/admin/)
        AuthUser = get_user_model()
        admin_username = os.environ.get('DJANGO_ADMIN_USER', 'admin')
        admin_email = os.environ.get('DJANGO_ADMIN_EMAIL', 'admin@finanstakip.xyz')
        admin_password = os.environ.get('DJANGO_ADMIN_PASSWORD', 'demo1234')

        admin_obj, created = AuthUser.objects.get_or_create(
            username=admin_username,
            defaults={'email': admin_email, 'is_staff': True, 'is_superuser': True},
        )
        if created or not admin_obj.is_superuser:
            admin_obj.email = admin_email
            admin_obj.is_staff = True
            admin_obj.is_superuser = True
            admin_obj.set_password(admin_password)
            admin_obj.save()

        self.stdout.write(
            self.style.SUCCESS(
                f'Demo verileri ve Canlı Admin Paneli (/admin/) hazır! Demo: {user.email} | Admin: {admin_username}'
            )
        )
