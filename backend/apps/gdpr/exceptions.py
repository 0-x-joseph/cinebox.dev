from rest_framework.exceptions import APIException


class ExportPending(APIException):
    status_code = 202
    default_detail = "The export is still being prepared."


class ExportFailed(APIException):
    status_code = 409
    default_detail = "The export could not be generated. Please try again."


class ExportExpired(APIException):
    status_code = 410
    default_detail = "This export has expired. Request a new one."


class ExportFileMissing(APIException):
    status_code = 410
    default_detail = "The export file is no longer available."


class ExportEmailMissing(APIException):
    status_code = 409
    default_detail = "Your account has no email address to send the link to."


class ExportUnavailable(APIException):
    status_code = 503
    default_detail = (
        "The export service is temporarily unavailable. Please try again later."
    )
