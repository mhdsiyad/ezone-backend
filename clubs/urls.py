from django.urls import path

from .views import PublicClubDetailView, PublicClubListView

urlpatterns = [
    path('', PublicClubListView.as_view(), name='public-clubs-list'),
    path('<int:pk>/', PublicClubDetailView.as_view(), name='public-club-detail'),
]
