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
        "views/cash_app_dashboard_views.xml",
        "views/cash_app_menu.xml",
    ],
    "application": True,
    "installable": True,
    "license": "LGPL-3",
}
