/**
 * "How to use Playbooks?" informer: remember collapsed state per browser.
 *
 * Only a boolean is stored (localStorage key below); there is no server state.
 * The informer renders expanded; this script collapses it before first paint of
 * interaction when the user previously hid it (BPE-08, spec VIEW_PLAYBOOK-09c).
 */
(function () {
    "use strict";

    var STORAGE_KEY = "mm-how-to-use-collapsed";
    var LOG_PREFIX = "[how-to-use]";

    function readCollapsed() {
        try {
            return window.localStorage.getItem(STORAGE_KEY) === "true";
        } catch (err) {
            console.warn(LOG_PREFIX, "localStorage unavailable; informer stays expanded");
            return false;
        }
    }

    function writeCollapsed(collapsed) {
        try {
            window.localStorage.setItem(STORAGE_KEY, collapsed ? "true" : "false");
        } catch (err) {
            console.warn(LOG_PREFIX, "could not remember informer state");
        }
    }

    function init() {
        var body = document.getElementById("how-to-use-body");
        var toggle = document.querySelector('[data-testid="playbook-how-to-use-toggle"]');
        if (!body || !toggle) {
            return;
        }
        if (readCollapsed()) {
            body.classList.remove("show");
            toggle.setAttribute("aria-expanded", "false");
            console.log(LOG_PREFIX, "restored collapsed state");
        }
        body.addEventListener("hide.bs.collapse", function () { writeCollapsed(true); });
        body.addEventListener("show.bs.collapse", function () { writeCollapsed(false); });
    }

    document.addEventListener("DOMContentLoaded", init);
})();
