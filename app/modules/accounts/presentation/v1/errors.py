from starlette.status import HTTP_500_INTERNAL_SERVER_ERROR

from app.modules.accounts.application.ports import AccountReadError, AccountWriteError
from app.utils.app_exceptions import AppExceptionCase


def storage_error_response(error: AccountReadError | AccountWriteError) -> AppExceptionCase:
    return AppExceptionCase(
        status_code=HTTP_500_INTERNAL_SERVER_ERROR,
        context={"reason": error.reason, "code": error.code},
    )
