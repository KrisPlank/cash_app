from lxml import etree

from odoo import fields
from odoo.tests import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestTransactionSearch(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        accounts = cls.env["account.account"].create([
            {"name": "Cash Search Bank 1", "code": "987601", "account_type": "asset_cash"},
            {"name": "Cash Search Bank 2", "code": "987602", "account_type": "asset_cash"},
            {"name": "Cash Search Category", "code": "987603", "account_type": "expense"},
        ])
        journals = cls.env["account.journal"].create([
            {
                "name": "Cash Search Bank 1",
                "code": "CSB1",
                "type": "bank",
                "default_account_id": accounts[0].id,
            },
            {
                "name": "Cash Search Bank 2",
                "code": "CSB2",
                "type": "bank",
                "default_account_id": accounts[1].id,
            },
        ])
        cls.registers = cls.env["cash.register"].create([
            {"journal_id": journal.id, "opening_balance": 100.0}
            for journal in journals
        ])
        cls.transactions = cls.env["cash.register.transaction"].create([
            {
                "register_id": register.id,
                "date": "2026-01-05",
                "description": "Search test",
                "account_id": accounts[2].id,
                "debit": 1.0,
            }
            for register in cls.registers
        ])

    def test_register_action_uses_removable_search_default(self):
        action = self.registers[0].action_open_transactions()
        self.assertIn(action.get("domain"), (False, None, [], "[]"))
        self.assertEqual(
            action["context"]["search_default_register_id"], self.registers[0].id
        )
        self.assertNotIn("cash_transaction_register_id", action["context"])

    def test_dashboard_pending_validation_counts_scheduled_drafts(self):
        dashboard = self.env["cash.app.dashboard"]
        before = dashboard.get_dashboard_data()["pending_validation"]
        self.transactions[1].copy()
        self.assertEqual(dashboard.get_dashboard_data()["pending_validation"], before)

        today = fields.Date.context_today(dashboard)
        schedules = self.env["cash.register.schedule"]
        scheduled_transactions = self.env["cash.register.transaction"]
        for register in self.registers:
            schedule = schedules.create({
                "register_id": register.id,
                "description": "Scheduled search test",
                "account_id": self.transactions[0].account_id.id,
                "credit": 20.0,
                "frequency": "daily",
                "start_date": today,
                "end_date": today,
            })
            schedule._generate_due_transactions(today)
            scheduled_transactions |= scheduled_transactions.search([
                ("schedule_id", "=", schedule.id),
            ])
        self.assertTrue(all(scheduled_transactions.mapped("is_scheduled")))
        self.assertFalse(any(self.transactions.mapped("is_scheduled")))
        self.assertEqual(dashboard.get_dashboard_data()["pending_validation"], before + 2)

        view = self.env.ref("cash_app.view_cash_register_transaction_search")
        search = etree.fromstring(view.arch_db.encode())
        draft_domain = safe_eval(search.xpath("./filter[@name='draft']")[0].get("domain"))
        scheduled_filter = search.xpath("./filter[@name='scheduled']")[0]
        self.assertEqual(scheduled_filter.getprevious().tag, "separator")
        scheduled_domain = safe_eval(scheduled_filter.get("domain"))
        candidates = self.transactions | scheduled_transactions
        matching = candidates.search([
            ("id", "in", candidates.ids),
            *draft_domain,
            *scheduled_domain,
        ])
        self.assertEqual(set(matching.ids), set(scheduled_transactions.ids))

        scheduled_transactions[0].action_post()
        self.assertEqual(dashboard.get_dashboard_data()["pending_validation"], before + 1)
        legacy = scheduled_transactions[1]
        legacy.write({"generated_by_schedule": False})
        self.assertTrue(legacy.is_scheduled)
        legacy.schedule_id.unlink()
        self.assertTrue(legacy.is_scheduled)
        self.assertEqual(dashboard.get_dashboard_data()["pending_validation"], before + 1)

    def test_dashboard_register_drafts_and_scheduled_net(self):
        dashboard = self.env["cash.app.dashboard"]
        before = dashboard.get_dashboard_data()
        today = fields.Date.context_today(dashboard)
        schedule = self.env["cash.register.schedule"].create({
            "register_id": self.registers[0].id,
            "description": "Scheduled withdrawal",
            "account_id": self.transactions[0].account_id.id,
            "credit": 20.0,
            "frequency": "daily",
            "start_date": today,
            "end_date": today,
        })
        schedule._generate_due_transactions(today)
        self.env["cash.register.transaction"].create({
            "register_id": self.registers[1].id,
            "date": today,
            "description": "Manual withdrawal",
            "account_id": self.transactions[0].account_id.id,
            "credit": 7.0,
        })
        self.transactions[0].action_post()

        data = dashboard.get_dashboard_data()
        registers = {register["id"]: register for register in data["registers"]}
        self.assertEqual(
            registers[self.registers[0].id]["pending_validation"],
            {"count": 1, "net": -20.0},
        )
        self.assertEqual(
            registers[self.registers[1].id]["pending_validation"],
            {"count": 2, "net": -6.0},
        )
        self.assertEqual(data["pending_validation"], before["pending_validation"] + 1)
        self.assertAlmostEqual(
            data["pending_validation_net"], before["pending_validation_net"] - 20.0
        )

    def test_balance_search_is_not_restricted_by_old_register_context(self):
        transactions = self.env["cash.register.transaction"].with_context(
            cash_transaction_register_id=self.registers[0].id
        ).search([
            ("id", "in", self.transactions.ids),
            ("balance", "=", 100.0),
        ])
        self.assertEqual(set(transactions.ids), set(self.transactions.ids))

    def test_return_to_list_has_no_fixed_register_domain(self):
        action = self.transactions[0].with_context(
            cash_transaction_list=True,
            cash_transaction_register_id=self.registers[0].id,
        )._action_return_to_transaction_list()
        self.assertIn(action.get("domain"), (False, None, [], "[]"))
