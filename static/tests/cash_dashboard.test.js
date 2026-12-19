import { expect, test } from "@odoo/hoot";
import { CashAppDashboard } from "@cash_app/js/cash_dashboard";

const dashboard = Object.create(CashAppDashboard.prototype);
const currency = { symbol: "$", position: "before", decimal_places: 2 };

function chart(income, expense, net, axisStep) {
    return dashboard.buildChart({
        currency,
        weeks: [{ start: "2025-01-01", income, expense, net }],
    }, undefined, undefined, axisStep);
}

test("dashboard chart scales in 500-unit steps", () => {
    for (const [amount, expected] of [
        [0, 500],
        [500, 500],
        [500.01, 1000],
        [1000, 1000],
        [1000.01, 1500],
    ]) {
        expect(chart(amount, 0, amount).axisLabels.map((tick) => tick.value)).toEqual([
            expected,
            0,
            -expected,
        ]);
    }
});

test("scheduled dashboard chart scales in 50-unit steps", () => {
    for (const [amount, expected] of [
        [0, 50],
        [50, 50],
        [50.01, 100],
        [100, 100],
        [100.01, 150],
    ]) {
        expect(chart(amount, 0, amount, 50).axisLabels.map((tick) => tick.value)).toEqual([
            expected,
            0,
            -expected,
        ]);
    }
    expect(chart(0, 75, -75, 50).axisLabels[0].value).toBe(100);
    expect(chart(0, 0, -100.01, 50).axisLabels[0].value).toBe(150);
});

test("dashboard chart accommodates withdrawals and net values", () => {
    const withdrawal = chart(0, 750, -750);
    expect(withdrawal.axisLabels.map((tick) => tick.value)).toEqual([1000, 0, -1000]);
    expect(withdrawal.bars[0].expense.y + withdrawal.bars[0].expense.height).toBe(
        113.25
    );
    expect(chart(0, 0, -1001).axisLabels[0].value).toBe(1500);
});

test("dashboard chart reserves space for its currency labels", () => {
    const result = chart(0, 0, 0);
    expect(result.axisLabels[0].label.includes("$")).toBe(true);
    expect(result.axisLabels[1].label).toBe(dashboard.formatAxisAmount(currency, 0));
    expect(result.axisLabels[1].y).toBe(result.zeroY);
    expect(result.axisLabels[2].label).toBe(`-${result.axisLabels[0].label}`);
    expect(result.axisLeft > 10).toBe(true);
    expect(result.bars[0].income.x > result.axisLeft).toBe(true);
});

test("dashboard plot frame matches the chart limits", () => {
    const result = chart(500, 500, 0);
    expect(result.plotTop).toBe(result.axisLabels[0].y);
    expect(result.plotTop + result.plotHeight).toBe(result.axisLabels[2].y);
    expect(result.bars[0].income.y).toBe(result.plotTop);
    expect(result.bars[0].expense.y + result.bars[0].expense.height).toBe(
        result.plotTop + result.plotHeight
    );
    expect(result.bars[0].expense.x + result.bars[0].width <= result.axisRight).toBe(true);
});

test("register cards stay in one horizontally scrollable row", () => {
    const row = document.createElement("div");
    row.className = "o_cash_dashboard_registers";
    row.style.width = "600px";
    for (let index = 0; index < 4; index++) {
        const card = document.createElement("div");
        card.className = "o_cash_dashboard_register_column";
        card.textContent = `Register ${index + 1}`;
        row.append(card);
    }
    document.body.append(row);
    try {
        const tops = Array.from(row.children, (card) => card.getBoundingClientRect().top);
        expect(new Set(tops).size).toBe(1);
        expect(getComputedStyle(row).overflowX).toBe("auto");
        expect(row.scrollWidth > row.clientWidth).toBe(true);
        for (const card of Array.from(row.children).slice(1)) {
            card.remove();
        }
        expect(row.scrollWidth <= row.clientWidth).toBe(true);
    } finally {
        row.remove();
    }
});
