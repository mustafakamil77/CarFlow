"""Fleet views, split by area. Names are re-exported so imports such as
``from fleet.views import CarListView`` keep working."""

from .cars import (  # noqa: F401
    CarConditionCreateView,
    CarCostCreateView,
    CarCreateView,
    CarDeleteView,
    CarDetailView,
    CarEventCreateView,
    CarImageUploadView,
    CarListView,
    CarMapView,
    CarUpdateView,
)

from .branches import (  # noqa: F401
    BranchCreateView,
    BranchDeleteView,
    BranchDetailView,
    BranchDocumentCreateView,
    BranchDocumentDeleteView,
    BranchDocumentDetailView,
    BranchDocumentUpdateView,
    BranchListView,
    BranchUpdateView,
)

from .documents import (  # noqa: F401
    CarDocumentCreateView,
    CarDocumentDeleteView,
    CarDocumentDetailView,
    CarDocumentUpdateView,
)

from .handover import (  # noqa: F401
    CarHandoverEventDeleteView,
    CarHandoverEventDetailView,
    CarHandoverEventEditView,
    CarHandoverEventPDFView,
    CarHandoverPrintView,
    CarHandoverView,
    CarHandoverVoucherPDFView,
    CarReturnEventDetailView,
    CarReturnView,
)

from .accidents import (  # noqa: F401
    CarAccidentCreateView,
    CarAccidentDeleteView,
    CarAccidentDetailView,
    CarAccidentUpdateView,
)
