from datetime import date, datetime, timedelta
from unittest.mock import patch

from lxml import etree

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestCashSchedule(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        accounts = cls.env["account.account"].create([
            {"name": "Schedule Bank", "code": "987611", "account_type": "asset_cash"},
            {"name": "Schedule Category", "code": "987612", "account_type": "expense"},
        ])
        journal = cls.env["account.journal"].create({
            "name": "Schedule Bank",
            "code": "CSCH",
            "type": "bank",
            "default_account_id": accounts[0].id,
        })
        cls.register = cls.env["cash.register"].create({"journal_id": journal.id})
        cls.category = accounts[1]

    def make_schedule(self, **values):
        return self.env["cash.register.schedule"].create({
            "register_id": self.register.id,
            "description": "Scheduled bill",
            "account_id": self.category.id,
            "credit": 20.0,
            **values,
        })

    def test_schedule_actions_default_to_removable_active_filter(self):
        running = self.make_schedule()
        paused = self.make_schedule()
        paused.action_pause()
        action = self.env.ref("cash_app.action_cash_register_schedules")
        register_action = self.register.action_open_schedules()
        self.assertEqual(safe_eval(action.context)["search_default_running"], 1)
        self.assertEqual(register_action["context"]["search_default_running"], 1)
        self.assertEqual(
            register_action["context"]["search_default_register_id"], self.register.id
        )
        self.assertIn(action.domain, (False, None, "[]"))
        self.assertIn(register_action.get("domain"), (False, None, [], "[]"))

        view = self.env.ref("cash_app.view_cash_register_schedule_search")
        search = etree.fromstring(view.arch_db.encode())
        active = search.xpath("./filter[@name='running']")[0]
        domain = safe_eval(active.get("domain"))
        schedules = self.env["cash.register.schedule"]
        selected = [("id", "in", (running | paused).ids)]
        self.assertEqual(schedules.search(selected + domain), running)
        self.assertEqual(set(schedules.search(selected).ids), {running.id, paused.id})

    def test_new_schedule_register_selector_finds_existing_register(self):
        action = self.env.ref("cash_app.action_cash_register_schedules")
        schedules = self.env["cash.register.schedule"].with_context(
            {}, **safe_eval(action.context)
        )
        self.assertFalse(schedules.default_get(["register_id"]).get("register_id"))
        view = schedules.get_view(
            self.env.ref("cash_app.view_cash_register_schedule_form").id, "form"
        )
        form = etree.fromstring(view["arch"].encode())
        register_field = form.xpath("//field[@name='register_id']")[0]
        domain = safe_eval(register_field.get("domain"))
        self.assertIn(self.register, self.env["cash.register"].search(domain))

    def test_schedule_form_populates_dates_and_saves(self):
        start = date(2026, 1, 15)
        new_start = date(2026, 2, 15)
        default_form = Form(self.env["cash.register.schedule"])
        today = fields.Date.context_today(self.env["cash.register.schedule"])
        self.assertEqual(default_form.next_date, today)
        self.assertEqual(default_form.next_run_date, today)
        schedules = self.env["cash.register.schedule"].with_context(default_start_date=start)
        form = Form(schedules)
        self.assertEqual(form.next_date, start)
        self.assertEqual(form.next_run_date, start)
        form.register_id = self.register
        form.description = "Scheduled bill"
        form.account_id = self.category
        form.credit = 20.0
        form.start_date = new_start
        self.assertEqual(form.next_date, new_start)
        self.assertEqual(form.next_run_date, new_start)
        schedule = form.save()
        self.assertEqual(schedule.next_date, new_start)
        self.assertEqual(schedule.next_run_date, new_start)

    def test_default_start_date_is_used_for_server_created_schedule(self):
        start = date(2026, 1, 15)
        schedule = self.env["cash.register.schedule"].with_context(
            default_start_date=start
        ).create({
            "register_id": self.register.id,
            "description": "Scheduled bill",
            "account_id": self.category.id,
            "credit": 20.0,
        })
        self.assertEqual(schedule.start_date, start)
        self.assertEqual(schedule.next_date, start)
        self.assertEqual(schedule.next_run_date, start)

    def test_opening_generated_schedule_keeps_advanced_dates(self):
        start = date(2026, 1, 15)
        schedule = self.make_schedule(frequency="monthly", start_date=start)
        schedule._generate_due_transactions(start)
        form = Form(schedule)
        self.assertEqual(form.next_date, date(2026, 2, 15))
        self.assertEqual(form.next_run_date, date(2026, 2, 15))
        form.description = "Updated bill"
        form.save()
        self.assertEqual(schedule.next_date, date(2026, 2, 15))

    def test_dashboard_scheduled_totals_include_today_generated_and_pending(self):
        schedule = self.make_schedule(
            frequency="daily", start_date=date(2024, 1, 1), end_date=date(2024, 1, 6)
        )
        schedule._generate_due_transactions(date(2024, 1, 2))
        transactions = self.env["cash.register.transaction"].search(
            [("schedule_id", "=", schedule.id)], order="date"
        )
        for transaction, created in zip(
            transactions, (datetime(2024, 1, 3, 3), datetime(2024, 1, 3, 7))
        ):
            self.env.cr.execute(
                "UPDATE cash_register_transaction SET create_date = %s WHERE id = %s",
                [created, transaction.id],
            )
        transactions.invalidate_recordset(["create_date"])
        self.make_schedule(
            frequency="weekly", start_date=date(2024, 1, 4),
            end_date=date(2024, 1, 11), debit=10.0, credit=0.0,
        )
        paused = self.make_schedule(frequency="daily", start_date=date(2024, 1, 1))
        paused.action_pause()

        totals = self.env["cash.app.dashboard"].with_context(
            tz="America/Chicago"
        )._get_scheduled_summary(date(2024, 1, 3))["totals"]
        self.assertEqual(totals["completed_month"], {"count": 2, "debit": 0.0, "credit": 40.0})
        self.assertEqual(totals["today"], {"count": 2, "debit": 0.0, "credit": 40.0})
        self.assertEqual(totals["week"], {"count": 5, "debit": 10.0, "credit": 80.0})
        self.assertEqual(totals["month"], {"count": 6, "debit": 20.0, "credit": 80.0})
        self.assertEqual(totals["year"], totals["month"])

    def test_dashboard_week_can_extend_into_next_year(self):
        self.make_schedule(
            frequency="daily", start_date=date(2024, 12, 31),
            end_date=date(2025, 1, 3),
        )
        totals = self.env["cash.app.dashboard"]._get_scheduled_summary(
            date(2024, 12, 31)
        )["totals"]
        self.assertEqual(totals["today"]["count"], 1)
        self.assertEqual(totals["week"]["count"], 4)
        self.assertEqual(totals["month"]["count"], 1)
        self.assertEqual(totals["year"]["count"], 1)

    def test_dashboard_forecast_projects_six_months_across_year_end(self):
        self.make_schedule(
            frequency="monthly",
            start_date=date(2024, 10, 25),
            end_date=date(2025, 4, 25),
            additional_date_ids=[
                Command.create({"date": date(2025, 1, 10)}),
                Command.create({"date": date(2025, 1, 25)}),
            ],
        )
        self.make_schedule(
            frequency="monthly", start_date=date(2025, 4, 1),
            end_date=date(2025, 4, 1), debit=10.0, credit=0.0,
        )
        self.make_schedule(frequency="monthly", start_date=date(2025, 5, 1))
        paused = self.make_schedule(
            frequency="monthly", start_date=date(2024, 11, 1), credit=100.0,
        )
        paused.action_pause()
        completed = self.make_schedule(
            frequency="daily", start_date=date(2024, 11, 19),
            end_date=date(2024, 11, 19), credit=900.0,
        )
        completed._generate_due_transactions(date(2024, 11, 19))

        forecast = self.env["cash.app.dashboard"]._get_scheduled_summary(
            date(2024, 11, 20)
        )["forecast"]
        self.assertEqual(
            [month["start"] for month in forecast],
            ["2024-11-01", "2024-12-01", "2025-01-01",
             "2025-02-01", "2025-03-01", "2025-04-01"],
        )
        self.assertEqual([month["credit"] for month in forecast], [20, 20, 40, 20, 20, 20])
        self.assertEqual([month["debit"] for month in forecast], [0, 0, 0, 0, 0, 10])

    def test_dashboard_keeps_generated_transactions_after_schedule_deletion(self):
        dashboard = self.env["cash.app.dashboard"].with_context(tz="UTC")
        today = fields.Date.context_today(dashboard)
        schedule = self.make_schedule(frequency="daily", start_date=today)
        schedule._generate_due_transactions(today)
        transaction = self.env["cash.register.transaction"].search([
            ("schedule_id", "=", schedule.id),
        ])
        self.assertTrue(transaction.generated_by_schedule)
        transaction.write({"generated_by_schedule": False})
        schedule.unlink()
        self.assertFalse(transaction.schedule_id)
        self.assertTrue(transaction.generated_by_schedule)
        totals = dashboard._get_scheduled_summary(today)["totals"]
        self.assertGreaterEqual(totals["completed_month"]["count"], 1)
        self.assertGreaterEqual(totals["today"]["count"], 1)

    def test_calendar_frequencies_keep_original_day(self):
        cases = [
            ("daily", date(2024, 1, 31), date(2024, 2, 1)),
            ("weekly", date(2024, 1, 31), date(2024, 2, 7)),
            ("monthly", date(2024, 1, 31), date(2024, 2, 29)),
            ("quarterly", date(2024, 1, 31), date(2024, 4, 30)),
            ("yearly", date(2024, 2, 29), date(2025, 2, 28)),
        ]
        for frequency, start, expected in cases:
            schedule = self.make_schedule(frequency=frequency, start_date=start)
            self.assertEqual(schedule._next_occurrence(), expected)

        monthly = self.make_schedule(frequency="monthly", start_date=date(2024, 1, 31))
        monthly.write({"next_date": date(2024, 2, 29)})
        self.assertEqual(monthly._next_occurrence(), date(2024, 3, 31))
        yearly = self.make_schedule(frequency="yearly", start_date=date(2024, 2, 29))
        yearly.write({"next_date": date(2027, 2, 28)})
        self.assertEqual(yearly._next_occurrence(), date(2028, 2, 29))

    def test_once_schedule_generates_start_and_additional_dates(self):
        start = date(2024, 1, 1)
        schedule = self.make_schedule(
            frequency="once",
            start_date=start,
            additional_date_ids=[
                Command.create({"date": start}),
                Command.create({"date": date(2024, 1, 10)}),
                Command.create({"date": date(2024, 2, 2)}),
            ],
        )
        self.assertEqual(
            schedule._calendar_occurrence_dates(start, date(2024, 12, 31)),
            [start, date(2024, 1, 10), date(2024, 2, 2)],
        )
        summary = self.env["cash.app.dashboard"]._get_scheduled_summary(start)
        self.assertEqual(summary["totals"]["month"]["count"], 2)
        self.assertEqual([month["credit"] for month in summary["forecast"][:2]], [40, 20])

        self.assertEqual(schedule._generate_due_transactions(start), 1)
        self.assertFalse(schedule.next_date)
        self.assertEqual(schedule.next_run_date, date(2024, 1, 10))
        self.assertEqual(schedule.state, "running")
        self.assertEqual(
            schedule._calendar_occurrence_dates(start, date(2024, 12, 31)),
            [date(2024, 1, 10), date(2024, 2, 2)],
        )
        self.assertEqual(schedule._generate_due_transactions(date(2024, 2, 2)), 2)
        self.assertEqual(schedule.state, "completed")
        self.assertFalse(schedule.next_run_date)
        self.assertEqual(schedule._generate_due_transactions(date(2025, 1, 1)), 0)
        transactions = self.env["cash.register.transaction"].search(
            [("schedule_id", "=", schedule.id)], order="date"
        )
        self.assertEqual(
            transactions.mapped("date"), [start, date(2024, 1, 10), date(2024, 2, 2)]
        )

    def test_once_completed_schedule_can_add_dates_without_repeating_start(self):
        start = date(2024, 1, 1)
        form = Form(self.env["cash.register.schedule"])
        form.register_id = self.register
        form.description = "One-time bill"
        form.account_id = self.category
        form.credit = 20.0
        form.start_date = start
        form.frequency = "once"
        schedule = form.save()
        self.assertEqual(schedule._generate_due_transactions(start), 1)
        self.assertEqual(schedule.state, "completed")
        self.assertFalse(schedule.next_date)
        self.assertEqual(schedule._calendar_occurrence_dates(start, date(2024, 12, 31)), [])
        with self.assertRaises(UserError):
            schedule.action_resume()

        past = self.env["cash.register.schedule.date"].create({
            "schedule_id": schedule.id, "date": start,
        })
        self.assertTrue(past.processed)
        self.assertEqual(schedule.state, "completed")
        self.env["cash.register.schedule.date"].create({
            "schedule_id": schedule.id, "date": date(2024, 1, 10),
        })
        self.assertEqual(schedule.state, "running")
        self.assertEqual(schedule.next_run_date, date(2024, 1, 10))
        self.assertEqual(schedule._generate_due_transactions(date(2024, 1, 10)), 1)
        self.assertEqual(schedule.state, "completed")
        self.assertEqual(
            self.env["cash.register.transaction"].search_count([("schedule_id", "=", schedule.id)]),
            2,
        )

    def test_catch_up_creates_drafts_once_through_inclusive_end(self):
        schedule = self.make_schedule(
            frequency="monthly",
            start_date=date(2024, 1, 31),
            end_date=date(2024, 4, 30),
        )
        self.assertEqual(schedule._generate_due_transactions(date(2024, 5, 10)), 4)
        transactions = self.env["cash.register.transaction"].search(
            [("schedule_id", "=", schedule.id)], order="date, id"
        )
        self.assertEqual(
            transactions.mapped("date"),
            [date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 31), date(2024, 4, 30)],
        )
        self.assertEqual(set(transactions.mapped("state")), {"draft"})
        self.assertEqual(schedule.state, "completed")
        self.assertEqual(schedule._generate_due_transactions(date(2024, 5, 10)), 0)

    def test_pause_resume_and_bounded_catch_up(self):
        schedule = self.make_schedule(frequency="daily", start_date=date(2024, 1, 1))
        schedule.action_pause()
        self.assertEqual(schedule._generate_due_transactions(date(2024, 2, 1)), 0)
        schedule.action_resume()
        self.assertEqual(schedule._generate_due_transactions(date(2024, 2, 1), limit=2), 2)
        self.assertEqual(schedule.next_date, date(2024, 1, 3))
        self.assertEqual(schedule.state, "running")

    def test_schedule_validation_and_recurrence_lock(self):
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.make_schedule(
                start_date=date(2024, 2, 1), end_date=date(2024, 1, 31)
            )
        schedule = self.make_schedule(frequency="monthly", start_date=date(2024, 1, 31))
        schedule._generate_due_transactions(date(2024, 1, 31))
        with self.assertRaises(UserError), self.env.cr.savepoint():
            schedule.write({"frequency": "weekly"})

    def test_extra_dates_merge_with_recurring_dates_and_end(self):
        schedule = self.make_schedule(
            frequency="monthly",
            start_date=date(2024, 1, 31),
            end_date=date(2024, 5, 15),
            additional_date_ids=[
                Command.create({"date": date(2024, 2, 10)}),
                Command.create({"date": date(2024, 2, 29)}),
                Command.create({"date": date(2024, 5, 10)}),
            ],
        )
        self.assertEqual(schedule._generate_due_transactions(date(2024, 4, 30)), 5)
        self.assertEqual(schedule.state, "running")
        self.assertEqual(schedule.next_run_date, date(2024, 5, 10))
        due_schedules = self.env["cash.register.schedule"].search([
            ("id", "=", schedule.id),
            ("state", "=", "running"),
            ("next_run_date", "<=", date(2024, 5, 10)),
        ])
        self.assertEqual(due_schedules, schedule)
        self.assertEqual(schedule._generate_due_transactions(date(2024, 5, 15)), 1)
        transactions = self.env["cash.register.transaction"].search(
            [("schedule_id", "=", schedule.id)], order="date, id"
        )
        self.assertEqual(
            transactions.mapped("date"),
            [
                date(2024, 1, 31), date(2024, 2, 10), date(2024, 2, 29),
                date(2024, 3, 31), date(2024, 4, 30), date(2024, 5, 10),
            ],
        )
        self.assertEqual(schedule.state, "completed")
        self.assertTrue(all(schedule.additional_date_ids.mapped("processed")))
        self.assertEqual(schedule._generate_due_transactions(date(2024, 5, 15)), 0)

    def test_extra_date_added_after_completion_and_past_regular_date(self):
        schedule = self.make_schedule(
            frequency="monthly",
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 20),
        )
        schedule._generate_due_transactions(date(2024, 1, 1))
        self.assertEqual(schedule.state, "completed")
        self.env["cash.register.schedule.date"].create({
            "schedule_id": schedule.id, "date": date(2024, 1, 1)
        })
        self.assertEqual(schedule.state, "completed")
        self.assertTrue(schedule.additional_date_ids.processed)
        extra = self.env["cash.register.schedule.date"].create({
            "schedule_id": schedule.id, "date": date(2024, 1, 10)
        })
        self.assertEqual(schedule.state, "running")
        self.assertEqual(schedule.next_run_date, date(2024, 1, 10))
        self.assertEqual(schedule._generate_due_transactions(date(2024, 1, 20)), 1)
        self.assertTrue(extra.processed)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            extra.unlink()

    def test_extra_dates_must_be_within_schedule_dates(self):
        schedule = self.make_schedule(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
        )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.env["cash.register.schedule.date"].create({
                "schedule_id": schedule.id, "date": date(2024, 2, 1)
            })
        self.env["cash.register.schedule.date"].create({
            "schedule_id": schedule.id, "date": date(2024, 1, 25)
        })
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            schedule.write({"end_date": date(2024, 1, 20)})

    def test_extra_date_does_not_resume_a_paused_schedule(self):
        schedule = self.make_schedule(
            frequency="monthly", start_date=date(2024, 1, 1)
        )
        schedule.action_pause()
        self.env["cash.register.schedule.date"].create({
            "schedule_id": schedule.id, "date": date(2024, 1, 10)
        })
        self.assertEqual(schedule.state, "paused")
        self.assertEqual(schedule._generate_due_transactions(date(2024, 2, 1)), 0)

    def test_calendar_projects_recurring_and_extra_dates_without_duplicates(self):
        schedule = self.make_schedule(
            frequency="monthly",
            start_date=date(2024, 1, 31),
            end_date=date(2024, 4, 30),
            additional_date_ids=[
                Command.create({"date": date(2024, 2, 29)}),
                Command.create({"date": date(2024, 3, 10)}),
            ],
        )
        self.assertEqual(
            schedule._calendar_occurrence_dates(date(2024, 2, 15), date(2024, 5, 1)),
            [date(2024, 2, 29), date(2024, 3, 10), date(2024, 3, 31), date(2024, 4, 30)],
        )
        schedule._generate_due_transactions(date(2024, 2, 29))
        self.assertEqual(
            schedule._calendar_occurrence_dates(date(2024, 2, 15), date(2024, 3, 31)),
            [date(2024, 3, 10), date(2024, 3, 31)],
        )

    def test_calendar_limits_projection_to_two_years(self):
        schedule = self.make_schedule(
            frequency="daily", start_date=date(2023, 1, 1)
        )
        with patch.object(fields.Date, "context_today", return_value=date(2024, 1, 1)):
            occurrences = schedule.get_calendar_occurrences("2023-01-01", "2027-01-01")
        self.assertEqual(occurrences[0]["date"], "2024-01-01")
        self.assertEqual(occurrences[-1]["date"], "2026-01-01")
        self.assertEqual(len(occurrences), 732)
        self.assertTrue(all(item["schedule_id"] == schedule.id for item in occurrences))

    def test_calendar_projects_weekly_quarterly_and_leap_year_schedules(self):
        cases = [
            ("weekly", date(2024, 1, 31), date(2024, 2, 14),
             [date(2024, 2, 7), date(2024, 2, 14)]),
            ("quarterly", date(2024, 1, 31), date(2024, 10, 31),
             [date(2024, 4, 30), date(2024, 7, 31), date(2024, 10, 31)]),
            ("yearly", date(2024, 2, 29), date(2028, 2, 29),
             [date(2025, 2, 28), date(2026, 2, 28), date(2027, 2, 28), date(2028, 2, 29)]),
        ]
        for frequency, start, end, expected in cases:
            with self.subTest(frequency=frequency):
                schedule = self.make_schedule(frequency=frequency, start_date=start)
                schedule.action_pause()
                self.assertEqual(
                    schedule._calendar_occurrence_dates(start + timedelta(days=1), end),
                    expected,
                )
