from django.core.management.base import BaseCommand
from finance.services import ensure_demo_user_seeded


class Command(BaseCommand):
    help = 'Seeds the database with the demo user (Emir Kıdır) and realistic 6-month Turkish finance data across all 5 tables.'

    def handle(self, *args, **options):
        user = ensure_demo_user_seeded()
        self.stdout.write(
            self.style.SUCCESS(
                f'Demo verileri başarıyla yüklendi! Kullanıcı: {user.full_name} ({user.email} / demo1234)'
            )
        )
