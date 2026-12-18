{
    "name": "Control de efectivo RDD (Sayrax)",
    "version": "20.0.1.6.0",
    "author": "Erik DMR",
    "website": "https://sayrax.com",
    "category": "Point of Sale",
    "summary": "Entrega de sobres, depósitos e incidencias de efectivo",
    "depends": ["point_of_sale", "account_accountant", "mail"],
    "data": [
        "security/security.xml", "views/cash_views.xml", "views/cash_report_views.xml",
        "views/cash_close_report.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "rdd_cash_custody/static/src/app/cash_close.*",
            "rdd_cash_custody/static/src/app/card_auth.*",
        ],
    },
    "external_dependencies": {"python": ["xlsxwriter"]},
    "license": "LGPL-3",
    "installable": True,
    "application": True,
}
