import logging

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Create an HR employee record for every existing academic staff member."""
    teachers = env["university.teacher"].with_context(active_test=False).search(
        [("employee_id", "=", False)]
    )
    linked = 0
    for teacher in teachers:
        try:
            teacher._ensure_employee()
            linked += 1
        except Exception:
            _logger.exception(
                "Could not create an employee record for staff %s", teacher.display_name
            )
    _logger.info(
        "school_employees: linked %s of %s academic staff records to employees",
        linked,
        len(teachers),
    )
