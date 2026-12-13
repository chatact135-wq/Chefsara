from django.contrib import admin
from django.urls import path
from django.contrib.sitemaps.views import sitemap
from store.sitemaps import StaticViewSitemap, CategorySitemap, ProductSitemap
from store import views

sitemaps = {
    'static': StaticViewSitemap,
    'categories': CategorySitemap,
    'products': ProductSitemap,
}

urlpatterns = [
    path('sara-managment-portal/', admin.site.urls),
    path('', views.home_view, name='home'),
    path('product/<slug:product_slug>/', views.product_detail_view, name='product_detail'),
    path('category/<slug:category_slug>/', views.category_detail_view, name='category_detail'),
    path('terms/', views.terms_view, name='terms'),
    path('robots.txt', views.robots_txt_view, name='robots_txt'),

    # Ziina Payment & Webhook Routes
    path('process-ziina-payment/', views.process_ziina_payment, name='process_ziina_payment'),
    path('payment-success/', views.payment_success, name='payment_success'),
    path('payment-failure/', views.payment_failure, name='payment_failure'),
    path('webhooks/ziina/', views.ziina_webhook, name='ziina_webhook'),

    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
]
