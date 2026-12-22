from rest_framework.routers import SimpleRouter

from .views import CustodySiteViewSet

router = SimpleRouter()

router.register(
    'custody-sites',
    CustodySiteViewSet,
    basename='custody-site',
)

urlpatterns = router.urls