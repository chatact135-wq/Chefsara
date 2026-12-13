import os
import json
import hmac
import hashlib
import requests
from django.conf import settings
from django.http import JsonResponse, HttpResponse, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.shortcuts import render, get_object_or_404, redirect
from .models import Product, Category, HeroSlide, MenuItem, SiteContent, PromoCode, CateringInquiry, ContactInquiry, ShippingRate, Order

# --- ZIINA API KEY ---
ZIINA_API_KEY = os.environ.get('ZIINA_API_KEY', 'O9Uf/VlL49DsIarGi1UzZA2IwqSEcYNa2EtECMNcJuyjAcSNtY/19FvToVb6831H')


def get_smart_shipping_dict():
    shipping_rates = ShippingRate.objects.filter(is_active=True)
    rates_list = []
    for sr in shipping_rates:
        keys = []
        if sr.location_name:
            keys.extend([k.strip().lower() for k in sr.location_name.split(',')])
        if sr.location_name_ar:
            keys.extend([k.strip().lower() for k in sr.location_name_ar.split(',')])
        rates_list.append({
            'fee': float(sr.shipping_fee),
            'keywords': [k for k in keys if k]
        })
    return json.dumps(rates_list)


def get_uae_only_names():
    names = []
    for p in Product.objects.filter(uae_only=True):
        names.append(p.name)
        if p.name_ar:
            names.append(p.name_ar)
    return json.dumps(names)


def home_view(request):
    if request.method == 'POST':
        if 'catering_submit' in request.POST:
            CateringInquiry.objects.create(
                name=request.POST.get('name'),
                phone=request.POST.get('phone'),
                event_date=request.POST.get('event_date')
            )
            return redirect('home')
        elif 'contact_submit' in request.POST:
            ContactInquiry.objects.create(
                name=request.POST.get('name'),
                email=request.POST.get('email'),
                message=request.POST.get('message')
            )
            return redirect('home')

    slides = HeroSlide.objects.all()
    categories = Category.objects.all().order_by('sort_order')
    products = Product.objects.filter(show_on_home=True)
    promo_codes = PromoCode.objects.filter(is_active=True)
    promo_dict = {p.code.upper(): p.discount_percentage for p in promo_codes}

    context = {
        'slides': slides,
        'categories': categories,
        'products': products,
        'promo_dict': promo_dict,
        'shipping_dict': get_smart_shipping_dict(),
        'default_shipping': 25.00,
        'uae_only_names': get_uae_only_names(),
    }
    return render(request, 'store/index.html', context)


def product_detail_view(request, product_slug):
    product = get_object_or_404(Product, slug=product_slug)
    categories = Category.objects.all().order_by('sort_order')
    promo_codes = PromoCode.objects.filter(is_active=True)
    promo_dict = {p.code.upper(): p.discount_percentage for p in promo_codes}

    related_products = list(Product.objects.filter(category=product.category).exclude(id=product.id)[:3])
    if len(related_products) < 3:
        needed = 3 - len(related_products)
        existing_ids = [product.id] + [p.id for p in related_products]
        fallback_products = list(Product.objects.exclude(id__in=existing_ids).order_by('?')[:needed])
        related_products.extend(fallback_products)

    context = {
        'product': product,
        'categories': categories,
        'promo_dict': promo_dict,
        'related_products': related_products,
        'shipping_dict': get_smart_shipping_dict(),
        'default_shipping': 25.00,
        'uae_only_names': get_uae_only_names(),
    }
    return render(request, 'store/product_detail.html', context)


def category_detail_view(request, category_slug):
    category = get_object_or_404(Category, slug=category_slug)
    categories = Category.objects.all().order_by('sort_order')
    products = category.products.all()
    promo_codes = PromoCode.objects.filter(is_active=True)
    promo_dict = {p.code.upper(): p.discount_percentage for p in promo_codes}

    context = {
        'category': category,
        'categories': categories,
        'products': products,
        'promo_dict': promo_dict,
        'shipping_dict': get_smart_shipping_dict(),
        'default_shipping': 25.00,
        'uae_only_names': get_uae_only_names(),
    }
    return render(request, 'store/category_detail.html', context)


def terms_view(request):
    categories = Category.objects.all().order_by('sort_order')
    promo_codes = PromoCode.objects.filter(is_active=True)
    promo_dict = {p.code.upper(): p.discount_percentage for p in promo_codes}

    context = {
        'categories': categories,
        'promo_dict': promo_dict,
        'shipping_dict': get_smart_shipping_dict(),
        'default_shipping': 25.00,
        'uae_only_names': get_uae_only_names(),
    }
    return render(request, 'store/terms.html', context)


def robots_txt_view(request):
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /process-ziina-payment/",
        "Disallow: /payment-success/",
        "Disallow: /payment-failure/",
        "Disallow: /webhooks/",
        "",
        "Sitemap: https://bychefsara.com/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


@csrf_exempt
def process_ziina_payment(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            total_amount = float(data.get('total_amount', 0))
            cart_items = data.get('cart_items', [])
            customer_name = str(data.get('customer_name', '')).strip()
            customer_phone = str(data.get('customer_phone', '')).strip()
            raw_address = str(data.get('customer_address', '')).strip()

            # Block empty/bot ghost orders before saving to database
            if total_amount <= 0 or not cart_items or not customer_name or not customer_phone:
                return JsonResponse({'success': False, 'error': 'Invalid or incomplete order details.'}, status=400)

            amount_in_fils = int(round(total_amount * 100))
            cart_text = "\n".join([f"{item['quantity']}x {item['name']} (AED {item['price']})" for item in cart_items])

            lat = data.get('latitude', '')
            lng = data.get('longitude', '')

            final_address = raw_address
            if lat and lng:
                final_address += f"\n\n--- EXACT MAP PIN ---\nCoordinates: {lat}, {lng}\nGoogle Maps: https://maps.google.com/?q={lat},{lng}"

            new_order = Order.objects.create(
                customer_name=customer_name,
                customer_phone=customer_phone,
                customer_address=final_address,
                cart_summary=cart_text,
                total_amount=total_amount,
                is_paid=False
            )

            url = "https://api-v2.ziina.com/api/payment_intent"
            payload = {
                "amount": amount_in_fils,
                "currency_code": "AED",
                "message": f"Order from BY CHEF SARA - {new_order.customer_name}",
                "success_url": request.build_absolute_uri(f'/payment-success/?ref={new_order.order_id}'),
                "cancel_url": request.build_absolute_uri('/payment-failure/'),
                "failure_url": request.build_absolute_uri('/payment-failure/'),
                "test": False
            }
            headers = {
                "Authorization": f"Bearer {ZIINA_API_KEY}",
                "Content-Type": "application/json"
            }

            response = requests.post(url, json=payload, headers=headers)

            try:
                response_data = response.json()
                if 'redirect_url' in response_data:
                    return JsonResponse({'success': True, 'redirect_url': response_data['redirect_url']})
                else:
                    return JsonResponse({'success': False, 'error': response.text})
            except Exception:
                return JsonResponse({'success': False, 'error': response.text})

        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})

    return JsonResponse({'success': False, 'error': 'Invalid Request'})


@csrf_exempt
@require_POST
def ziina_webhook(request):
    ziina_signature = request.headers.get('x-ziina-signature')
    if not ziina_signature or not settings.ZIINA_WEBHOOK_SECRET:
        return HttpResponseForbidden("Missing signature or webhook secret")

    payload = request.body
    secret = settings.ZIINA_WEBHOOK_SECRET.encode('utf-8')
    expected_signature = hmac.new(
        key=secret,
        msg=payload,
        digestmod=hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(ziina_signature, expected_signature):
        return HttpResponseForbidden("Invalid signature")

    try:
        event = json.loads(payload)
        if event.get('type') == 'payment.succeeded':
            order_id = event.get('data', {}).get('order_id')
            if order_id:
                Order.objects.filter(order_id=order_id).update(is_paid=True)
        return HttpResponse(status=200)
    except json.JSONDecodeError:
        return HttpResponse(status=400)


def payment_success(request):
    ref = request.GET.get('ref')
    if ref:
        try:
            order = Order.objects.get(order_id=ref)
            order.is_paid = True
            order.save()
        except Exception:
            pass
    return render(request, 'store/success.html', {'message': 'Thank you! Your payment was successful and your order is confirmed.'})


def payment_failure(request):
    return render(request, 'store/failure.html', {'message': 'Your payment was cancelled or failed. Please try again.'})
