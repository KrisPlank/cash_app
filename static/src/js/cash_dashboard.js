import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";

export class CashAppDashboard extends Component {
    static template = "cash_app.CashAppDashboard";

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.state = useState({ registers: [], scheduled: null });

        onWillStart(async () => {
            const result = await this.orm.call(
                "cash.app.dashboard",
                "get_dashboard_data",
                []
            );
            this.state.registers = result.registers.map((register) => ({
                ...register,
                chart: this.buildChart(register),
            }));
            this.state.scheduled = result.scheduled;
        });
    }

    get scheduleRows() {
        const totals = this.state.scheduled.totals;
        return [
            { key: "completed_month", label: _t("Completed this Month"), ...totals.completed_month },
            { key: "today", label: _t("Today"), ...totals.today },
            { key: "week", label: _t("This Week"), ...totals.week },
            { key: "month", label: _t("This Month"), ...totals.month },
            { key: "year", label: _t("This Year"), ...totals.year },
        ];
    }

    buildChart(register) {
        const width = 360;
        const height = 160;
        const left = 10;
        const right = 10;
        const top = 10;
        const bottom = 32;
        const plotWidth = width - left - right;
        const plotHeight = height - top - bottom;
        const largestValue = Math.max(
            0,
            ...register.weeks.flatMap((week) => [
                week.income,
                week.expense,
                Math.abs(week.net),
            ])
        );
        const range = largestValue || 1;
        const limit = range * 1.1;
        const yFor = (value) => top + ((limit - value) / (2 * limit)) * plotHeight;
        const zeroY = yFor(0);
        const groupWidth = plotWidth / register.weeks.length;
        const barWidth = Math.min(12, groupWidth * 0.25);
        const bars = register.weeks.map((week, index) => {
            const center = left + groupWidth * (index + 0.5);
            const incomeY = yFor(week.income);
            const expenseY = yFor(-week.expense);
            const label = this.formatWeekStart(week.start);
            return {
                key: week.start,
                label,
                center,
                width: barWidth,
                netY: yFor(week.net),
                income: {
                    x: center - barWidth - 1,
                    y: incomeY,
                    height: zeroY - incomeY,
                    title: `${label} income: ${this.formatMoney(
                        register.currency,
                        week.income
                    )}`,
                },
                expense: {
                    x: center + 1,
                    y: zeroY,
                    height: expenseY - zeroY,
                    title: `${label} expenses: ${this.formatMoney(
                        register.currency,
                        week.expense
                    )}`,
                },
                netTitle: `${label} net (income - expenses): ${this.formatMoney(
                    register.currency,
                    week.net
                )}`,
            };
        });

        return {
            zeroY,
            bars,
            netPoints: bars.map((bar) => `${bar.center},${bar.netY}`).join(" "),
        };
    }

    formatWeekStart(dateString) {
        const [year, month, day] = dateString.split("-").map(Number);
        return new Intl.DateTimeFormat(undefined, {
            month: "short",
            day: "numeric",
        }).format(new Date(year, month - 1, day));
    }

    formatMoney(currency, value) {
        const formatted = new Intl.NumberFormat(undefined, {
            minimumFractionDigits: currency.decimal_places,
            maximumFractionDigits: currency.decimal_places,
        }).format(value);
        if (!currency.symbol) {
            return formatted;
        }
        return currency.position === "before"
            ? `${currency.symbol}${formatted}`
            : `${formatted} ${currency.symbol}`;
    }

    createRegister() {
        return this.actionService.doAction("cash_app.action_cash_register_journals");
    }

    async openRegister(registerId) {
        const action = await this.orm.call(
            "cash.register",
            "action_open_cash_register",
            [[registerId]]
        );
        return this.actionService.doAction(action);
    }
}

registry.category("actions").add("cash_app.dashboard", CashAppDashboard);
