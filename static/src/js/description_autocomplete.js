import { onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { CharField, charField } from "@web/views/fields/char/char_field";

export class CashDescriptionAutocompleteField extends CharField {
    static template = "cash_app.DescriptionAutocompleteCharField";

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.state = useState({ suggestions: [] });

        onWillStart(async () => {
            const registerValue = this.props.record.data.register_id;
            const registerId = Array.isArray(registerValue)
                ? registerValue[0]
                : typeof registerValue === "number"
                  ? registerValue
                  : registerValue?.id;
            if (registerId) {
                this.state.suggestions = await this.orm.call(
                    "cash.register.transaction",
                    "get_description_suggestions",
                    [registerId]
                );
            }
        });
    }
}

registry.category("fields").add("cash_description_autocomplete", {
    ...charField,
    component: CashDescriptionAutocompleteField,
});
