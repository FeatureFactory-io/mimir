/**
 * Dirty-gated form action (IA §5.2 "Inline form action").
 *
 * A form marked `data-dirty-gated` keeps its `[data-dirty-action]` button hidden
 * until a field differs from the value it was rendered with, and hides it again
 * when the user restores the original selection. Works for checkboxes, radios,
 * selects and text-like inputs; no server state.
 */
(function () {
    "use strict";

    var LOG_PREFIX = "[dirty-form]";

    function fieldKey(field) {
        return field.name || field.id;
    }

    function fieldValue(field) {
        if (field.type === "checkbox" || field.type === "radio") {
            return field.checked ? "1" : "0";
        }
        return field.value;
    }

    function trackedFields(form) {
        return Array.prototype.filter.call(form.elements, function (field) {
            return fieldKey(field) && field.type !== "hidden" && field.type !== "submit"
                && field.type !== "button" && field.tagName !== "FIELDSET";
        });
    }

    function snapshot(fields) {
        var state = {};
        fields.forEach(function (field) {
            state[fieldKey(field) + "#" + fields.indexOf(field)] = fieldValue(field);
        });
        return state;
    }

    function initGatedForm(form) {
        var action = form.querySelector("[data-dirty-action]");
        if (!action) {
            return;
        }
        var fields = trackedFields(form);
        var initial = snapshot(fields);

        function refresh() {
            var current = snapshot(fields);
            var dirty = Object.keys(initial).some(function (key) {
                return initial[key] !== current[key];
            });
            if (action.hidden === dirty) {
                console.log(LOG_PREFIX, dirty ? "changed: showing action" : "restored: hiding action");
            }
            action.hidden = !dirty;
        }

        form.addEventListener("input", refresh);
        form.addEventListener("change", refresh);
        window.addEventListener("pageshow", refresh);
        refresh();
    }

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll("form[data-dirty-gated]").forEach(initGatedForm);
    });
})();
