"""Select the browser language without changing API values or authorization."""

# ruff: noqa: RUF001
# Allow the dotless i in translated strings.
from typing import cast

from fastapi import Request

from corebase_contracts import PasswordRecoveryDelivery

LANGUAGE_COOKIE = "corebase_language"


def browser_language(request: Request) -> str:
    choice = request.query_params.get("lang")
    if choice in ("en", "az"):
        return choice
    return "az" if request.cookies.get(LANGUAGE_COOKIE) == "az" else "en"


def recovery_delivery(request: Request) -> PasswordRecoveryDelivery | None:
    state = request.app.state
    if browser_language(request) == "az":
        delivery = getattr(state, "password_recovery_az", None)
        if delivery is not None:
            return cast(PasswordRecoveryDelivery, delivery)
    return cast(PasswordRecoveryDelivery | None, getattr(state, "password_recovery", None))


_AZ = {
    "Skip to content": "Məzmuna keç",
    "Interface language": "İnterfeys dili",
    "Sign in": "Daxil ol",
    "Company workspace": "Şirkətin iş sahəsi",
    "Use the workspace name your administrator gave you.": (
        "İnzibatçınızın verdiyi iş sahəsi adını yazın."
    ),
    "Email": "E-poçt",
    "Password": "Parol",
    "Invalid credentials.": "Giriş məlumatları yanlışdır.",
    "Home": "Ana səhifə",
    "Users": "İstifadəçilər",
    "Modules": "Modullar",
    "Sign out": "Çıx",
    "Welcome": "Xoş gəlmisiniz",
    "Hello, {name}. Choose what you want to manage.": (
        "Salam, {name}. İdarə etmək istədiyiniz bölməni seçin."
    ),
    "Manage your team": "Komandanı idarə et",
    "View your modules": "Modullarınıza baxın",
    "Your account is ready. Ask your administrator to give you access to your workspace.": (
        "Hesabınız hazırdır. İş sahəsinə giriş üçün inzibatçınızla əlaqə saxlayın."
    ),
    "Your modules": "Modullarınız",
    "Each module adds a part of your business. Your administrator manages access.": (
        "Hər modul işinizin bir hissəsini idarə etməyə kömək edir. "
        "Giriş icazələrini inzibatçınız idarə edir."
    ),
    "Modules available to your company": "Şirkətiniz üçün əlçatan modullar",
    "Module": "Modul",
    "Status": "Status",
    "Active": "Aktiv",
    "Paused": "Dayandırılıb",
    "Ready to activate": "Aktivləşdirməyə hazırdır",
    "Not active": "Qeyri-aktiv",
    "No modules have been set up yet. Contact your administrator to get started.": (
        "Hələ modul qurulmayıb. Başlamaq üçün inzibatçınızla əlaqə saxlayın."
    ),
    "Name": "Ad",
    "Assign role": "Rol təyin et",
    "Actions": "Əməliyyatlar",
    "disabled": "deaktiv",
    "active": "aktiv",
    "Role for {name}": "Rol · {name}",
    "Assign": "Təyin et",
    "Disable": "Deaktiv et",
    "No team members on this page.": "Bu səhifədə əməkdaş yoxdur.",
    "Team pages": "Komanda səhifələri",
    "Previous": "Əvvəlki",
    "Next": "Növbəti",
    "Create user": "İstifadəçi yarat",
    "Display name": "Görünən ad",
    "Sales": "Satış",
    "Purchase": "Satınalma",
    "Inventory": "Anbar",
    "Accounting": "Mühasibat",
    "Fleet": "Avtopark",
    "Maintenance": "Texniki xidmət",
    "Projects": "Layihələr",
    "Projects & Tasks": "Layihələr və tapşırıqlar",
    "Helpdesk": "Dəstək xidməti",
    "Foundation": "Əsas sistem",
}


def translate(language: str, label: str, **values: object) -> str:
    result = _AZ.get(label, label) if language == "az" else label
    return result.format(**values) if values else result
