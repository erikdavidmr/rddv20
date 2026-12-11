{
    "name": "Control de efectivo RDD (Sayrax)",
    "version": "20.0.1.4.0",
    "author": "Erik DMR",
    "website": "https://sayrax.com",
    "category": "Point of Sale",
    "summary": "Entrega de sobres, depósitos e incidencias de efectivo",
    "depends": ["point_of_sale", "account_accountant", "mail"],
    "data": ["security/security.xml", "views/cash_views.xml", "views/cash_report_views.xml"],
    "external_dependencies": {"python": ["xlsxwriter"]},
    "license": "LGPL-3",
    "installable": True,
    "application": True,
}
