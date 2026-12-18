import { onWillStart, useState } from "@odoo/owl";
import { usePosition } from "@web/core/position/position_hook";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { CharField, charField } from "@web/views/fields/char/char_field";

export class CashDescriptionAutocompleteField extends CharField {
    static template = "cash_app.DescriptionAutocompleteCharField";

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.state = useState({
            suggestions: [],
            filteredSuggestions: [],
            query: "",
            activeIndex: -1,
            isOpen: false,
        });
        usePosition("suggestions", () => this.input.el, {
            position: "bottom-start",
        });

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

    onDescriptionInput(event) {
        this.state.query = event.target.value;
        const query = this.state.query.trim().toLocaleLowerCase();
        this.state.filteredSuggestions = query
            ? this.state.suggestions.filter((suggestion) =>
                  suggestion.toLocaleLowerCase().includes(query)
              )
            : [];
        this.state.activeIndex = -1;
        this.state.isOpen = Boolean(query && this.state.filteredSuggestions.length);
    }

    onDescriptionKeydown(event) {
        const suggestions = this.state.filteredSuggestions;
        if (
            (event.key === "ArrowDown" || event.key === "ArrowUp") &&
            suggestions.length
        ) {
            const direction = event.key === "ArrowDown" ? 1 : -1;
            this.state.isOpen = true;
            this.state.activeIndex =
                this.state.activeIndex < 0
                    ? direction > 0
                        ? 0
                        : suggestions.length - 1
                    : (this.state.activeIndex + direction + suggestions.length) %
                      suggestions.length;
            event.preventDefault();
            event.stopPropagation();
        } else if (
            event.key === "Enter" &&
            this.state.isOpen &&
            this.state.activeIndex >= 0
        ) {
            event.preventDefault();
            event.stopPropagation();
            this.selectSuggestion(suggestions[this.state.activeIndex]);
        } else if (event.key === "Escape" && this.state.isOpen) {
            event.preventDefault();
            event.stopPropagation();
            this.state.isOpen = false;
            this.state.activeIndex = -1;
        }
    }

    onSuggestionMouseDown(event) {
        event.preventDefault();
    }

    onSuggestionMouseEnter(index) {
        this.state.activeIndex = index;
    }

    selectSuggestion(suggestion) {
        this.input.el.value = suggestion;
        this.input.el.dispatchEvent(new Event("input", { bubbles: true }));
        this.state.isOpen = false;
        this.state.activeIndex = -1;
        this.input.el.focus();
    }

    onBlur() {
        super.onBlur();
        this.state.isOpen = false;
    }
}

registry.category("fields").add("cash_description_autocomplete", {
    ...charField,
    component: CashDescriptionAutocompleteField,
});
