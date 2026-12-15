import re

from django.db import connection
from django.utils import timezone

from .models import Claim, DocumentReservation, claim_number_prefix


NUMBER_PREFIX = re.compile(r'^CLM-[0-9]{6}-[DF]')
RUNNING_NUMBER = re.compile(r'(CLM-[0-9]{6}-[DF])([0-9]+)')


def running_number(prefix, serial):
    return f'{prefix}{serial:03d}'


def canonical_number(number):
    """Pad a running number to three digits; other document numbers are returned unchanged."""
    match = RUNNING_NUMBER.fullmatch(number)
    return running_number(match[1], int(match[2])) if match else number


def find_claim(number):
    """Find a claim by number, treating D1 (saved before padding was introduced) and D001 as equal."""
    match = RUNNING_NUMBER.fullmatch(number)
    numbers = {number, canonical_number(number)}
    if match:
        numbers.add(f'{match[1]}{int(match[2])}')
    return Claim.objects.filter(number__in=numbers).first()


def lock_number(number):
    prefix = NUMBER_PREFIX.match(number)
    with connection.cursor() as cursor:
        if prefix:
            key = int(prefix[0][4:10]) * 2 + int(prefix[0].endswith('F'))
            cursor.execute('SELECT pg_advisory_xact_lock(%s, %s)', [17228, key])
        else:
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 17228))', [number])


def next_document_number(number=''):
    """Return the next free number in the series. It is final only while lock_number() is held."""
    prefix = NUMBER_PREFIX.match(number or claim_number_prefix())[0]

    def serials(numbers):
        return {int(match[2]) for match in map(RUNNING_NUMBER.fullmatch, numbers) if match}

    saved = serials(Claim.objects.filter(number__startswith=prefix).values_list('number', flat=True))
    reserved = serials(DocumentReservation.objects.filter(
        number__startswith=prefix, expires_at__gt=timezone.now(),
    ).values_list('number', flat=True))
    serial = max(saved, default=0) + 1
    while serial in reserved:
        serial += 1
    return running_number(prefix, serial)


def allocate_document_number(number):
    prefix = NUMBER_PREFIX.match(number or claim_number_prefix())[0]
    lock_number(prefix)
    return number if number and number != prefix else next_document_number(prefix)
