import { serializeDate } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { CalendarController } from "@web/views/calendar/calendar_controller";
import { CalendarModel } from "@web/views/calendar/calendar_model";
import { CalendarRenderer } from "@web/views/calendar/calendar_renderer";
import { CalendarCommonRenderer } from "@web/views/calendar/calendar_common/calendar_common_renderer";
import { calendarView } from "@web/views/calendar/calendar_view";

class CashScheduleCalendarModel extends CalendarModel {
    async loadRecords(data) {
        const { context, fieldNames, resModel } = this.meta;
        const schedules = await this.orm.searchRead(
            resModel,
            [...this.meta.domain, ...this.computeFiltersDomain(data)],
            [...new Set([...fieldNames, ...Object.keys(this.meta.activeFields)])],
            { context }
        );
        if (!schedules.length) {
            return {};
        }
        const occurrences = await this.orm.call(
            resModel,
            "get_calendar_occurrences",
            [
                schedules.map((schedule) => schedule.id),
                serializeDate(data.range.start),
                serializeDate(data.range.end),
            ],
            { context }
        );
        const schedulesById = new Map(schedules.map((schedule) => [schedule.id, schedule]));
        const records = {};
        for (const occurrence of occurrences) {
            const schedule = schedulesById.get(occurrence.schedule_id);
            const rawRecord = {
                ...schedule,
                [this.fieldMapping.date_start]: occurrence.date,
            };
            const record = this.normalizeRecord(rawRecord);
            record.scheduleId = schedule.id;
            record.id = `${schedule.id}_${occurrence.date}`;
            if (schedule.state !== "running") {
                const state = this.meta.fields.state.selection.find(
                    ([value]) => value === schedule.state
                );
                record.title = `${record.title} (${state ? state[1] : schedule.state})`;
            }
            records[record.id] = record;
        }
        return records;
    }
}

class CashScheduleCalendarController extends CalendarController {
    editRecord(record, context = {}) {
        return super.editRecord(
            { ...record, id: record.scheduleId, title: record.title },
            context
        );
    }
}

class CashScheduleCalendarCommonRenderer extends CalendarCommonRenderer {
    onClick(info) {
        return this.props.editRecord(this.props.model.records[info.event.id]);
    }
}

class CashScheduleCalendarRenderer extends CalendarRenderer {
    static components = {
        ...CalendarRenderer.components,
        day: CashScheduleCalendarCommonRenderer,
        week: CashScheduleCalendarCommonRenderer,
        month: CashScheduleCalendarCommonRenderer,
    };
}

registry.category("views").add("cash_schedule_occurrence_calendar", {
    ...calendarView,
    Model: CashScheduleCalendarModel,
    Controller: CashScheduleCalendarController,
    Renderer: CashScheduleCalendarRenderer,
});
