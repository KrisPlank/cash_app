import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";

export class CashAppDashboard extends Component {
    static template = "cash_app.CashAppDashboard";

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.state = useState({
            registers: [],
            scheduled: null,
            pendingValidation: 0,
            pendingValidationNet: 0,
        });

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
            this.state.pendingValidation = result.pending_validation;
            this.state.pendingValidationNet = result.pending_validation_net;
            const scheduled = result.scheduled;
            this.state.scheduled = {
                ...scheduled,
                chart: this.buildChart(
                    {
                        currency: scheduled.currency,
                        weeks: scheduled.forecast.map((month) => ({
                            start: month.start,
                            income: month.debit,
                            expense: month.credit,
                            net: month.debit - month.credit,
                        })),
                    },
                    (dateString) => this.formatMonth(dateString),
                    {
                        income: _t("deposits"),
                        expense: _t("withdrawals"),
                        net: _t("net (deposits - withdrawals)"),
                    },
                    50
                ),
            };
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

    buildChart(
        register,
        formatLabel = (dateString) => this.formatWeekStart(dateString),
        labels = {
            income: _t("income"),
            expense: _t("expenses"),
            net: _t("net (income - expenses)"),
        },
        axisStep = 500
    ) {
        const height = 160;
        const right = 10;
        const top = 10;
        const bottom = 32;
        const largestValue = Math.max(
            0,
            ...register.weeks.flatMap((week) => [
                week.income,
                week.expense,
                Math.abs(week.net),
            ])
        );
        const limit = Math.max(axisStep, Math.ceil(largestValue / axisStep) * axisStep);
        const plotHeight = height - top - bottom;
        const yFor = (value) => top + ((limit - value) / (2 * limit)) * plotHeight;
        const axisLabels = [limit, 0, -limit].map((value) => ({
            value,
            label: this.formatAxisAmount(register.currency, value),
            y: yFor(value),
        }));
        const left = Math.max(50, ...axisLabels.map((tick) => tick.label.length * 6.5 + 8));
        const width = Math.max(360, left + 250 + right);
        const plotWidth = width - left - right;
        const zeroY = yFor(0);
        const groupWidth = plotWidth / register.weeks.length;
        const barWidth = Math.min(12, groupWidth * 0.25);
        const bars = register.weeks.map((week, index) => {
            const center = left + groupWidth * (index + 0.5);
            const incomeY = yFor(week.income);
            const expenseY = yFor(-week.expense);
            const label = formatLabel(week.start);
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
                    title: `${label} ${labels.income}: ${this.formatMoney(
                        register.currency,
                        week.income
                    )}`,
                },
                expense: {
                    x: center + 1,
                    y: zeroY,
                    height: expenseY - zeroY,
                    title: `${label} ${labels.expense}: ${this.formatMoney(
                        register.currency,
                        week.expense
                    )}`,
                },
                netTitle: `${label} ${labels.net}: ${this.formatMoney(
                    register.currency,
                    week.net
                )}`,
            };
        });

        return {
            width,
            axisLeft: left,
            axisRight: width - right,
            plotTop: top,
            plotHeight,
            axisLabels,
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

    formatMonth(dateString) {
        const [year, month] = dateString.split("-").map(Number);
        return new Intl.DateTimeFormat(undefined, {
            month: "short",
            year: "2-digit",
        }).format(new Date(year, month - 1, 1));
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

    formatAxisAmount(currency, value) {
        const amount = this.formatMoney(
            { ...currency, decimal_places: 0 },
            Math.abs(value)
        );
        return value < 0 ? `-${amount}` : amount;
    }

    createRegister() {
        return this.actionService.doAction("cash_app.action_cash_register_journals");
    }

    openPendingValidation() {
        return this.actionService.doAction("cash_app.action_cash_register_transactions", {
            additionalContext: { search_default_draft: 1, search_default_scheduled: 1 },
        });
    }

    openRegisterDrafts(registerId) {
        return this.actionService.doAction("cash_app.action_cash_register_transactions", {
            additionalContext: {
                default_register_id: registerId,
                search_default_register_id: registerId,
                search_default_draft: 1,
            },
        });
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
