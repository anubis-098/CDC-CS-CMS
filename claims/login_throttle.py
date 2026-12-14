import hashlib
import logging

from django.conf import settings
from django.contrib.auth.views import LoginView
from django.core.cache import caches

logger = logging.getLogger(__name__)
LOCKED_MESSAGE = 'เข้าสู่ระบบผิดหลายครั้ง กรุณารอสักครู่แล้วลองใหม่'


def client_address(request):
    if settings.TRUST_X_FORWARDED_FOR:
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
        if forwarded:
            return forwarded
    return request.META.get('REMOTE_ADDR', '')


def failure_key(request, username):
    # Hash the pair so user names never appear in cache file names.
    identity = f'{client_address(request)}|{username.strip().casefold()}'
    return 'login-failures:' + hashlib.sha256(identity.encode()).hexdigest()


class ThrottledLoginView(LoginView):
    """Lock a user name from one address after repeated failed sign-ins."""

    def post(self, request, *args, **kwargs):
        cache = caches['shared']
        username = request.POST.get('username', '')
        self.key = failure_key(request, username)
        if cache.get(self.key, 0) >= settings.LOGIN_FAILURE_LIMIT:
            # Do not validate the form: that would still check the password.
            form = self.get_form_class()(request, initial={'username': username})
            context = self.get_context_data(form=form, lockout_message=LOCKED_MESSAGE)
            return self.render_to_response(context, status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        caches['shared'].delete(self.key)
        return super().form_valid(form)

    def form_invalid(self, form):
        cache = caches['shared']
        failures = cache.get(self.key, 0) + 1
        cache.set(self.key, failures, settings.LOGIN_LOCKOUT_SECONDS)
        if failures >= settings.LOGIN_FAILURE_LIMIT:
            logger.warning('Sign-in locked after %s failures from %s', failures, client_address(self.request))
        return super().form_invalid(form)
