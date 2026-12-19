{
    "name": "Cash",
    "version": "19.0.1.0.0",
    "category": "Accounting",
    "summary": "Simple cash registers built on Odoo accounting",
    "icon": "cash_app,static/description/icon.png",
    "depends": ["account"],
    "data": [
        "security/cash_app_security.xml",
        "security/ir.model.access.csv",
        "views/cash_register_views.xml",
        "views/cash_schedule_views.xml",
        "views/cash_app_dashboard_views.xml",
        "views/cash_app_menu.xml",
        "data/cash_schedule_cron.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "cash_app/static/src/js/cash_dashboard.js",
            "cash_app/static/src/js/cash_schedule_calendar.js",
            "cash_app/static/src/js/description_autocomplete.js",
            "cash_app/static/src/scss/cash_dashboard.scss",
            "cash_app/static/src/scss/description_autocomplete.scss",
            "cash_app/static/src/xml/cash_dashboard.xml",
            "cash_app/static/src/xml/description_autocomplete.xml",
        ],
        "web.assets_unit_tests": [
            "cash_app/static/tests/cash_dashboard.test.js",
        ],
    },
    "application": True,
    "installable": True,
    "license": "LGPL-3",
}
