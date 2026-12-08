from django.core.management.base import BaseCommand

from credit.services import FinancingEngine


class Command(BaseCommand):
    help = (
        "Delinquency sweep: marks unpaid past-due installments OVERDUE, recalculates late "
        "penalties, lowers repayment scores, and sets loans 60+ days late to DEFAULTED. "
        "Schedule it daily (e.g. cron or Render cron job). The admin and borrower pages "
        "also run it automatically when they load."
    )

    def handle(self, *args, **options):
        result = FinancingEngine.sync_overdue_status()
        self.stdout.write(self.style.SUCCESS(
            "Overdue sweep complete: "
            f"{result['newly_overdue']} installment(s) newly overdue, "
            f"{result['penalties_updated']} penalty update(s), "
            f"{result['score_deductions']} score deduction(s), "
            f"{result['loans_defaulted']} loan(s) defaulted, "
            f"{result['loans_restored']} loan(s) restored to active."
        ))
