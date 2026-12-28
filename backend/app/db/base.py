from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def import_models() -> None:
    """Import every SQLAlchemy model so metadata is complete."""
    from app.modules.appointments import models as _appointments  # noqa: F401
    from app.modules.audit import models as _audit  # noqa: F401
    from app.modules.auth import models as _auth  # noqa: F401
    from app.modules.care_profiles import models as _care_profiles  # noqa: F401
    from app.modules.doses import models as _doses  # noqa: F401
    from app.modules.medications import models as _medications  # noqa: F401
    from app.modules.pillbox import models as _pillbox  # noqa: F401
