"""Gmail over an app password: read new mail over IMAP (read-only: nothing is marked as read, moved or deleted) and send
an email over SMTP, which the assistant only does after you approve that exact draft in your private channel.

Only mail that looks like a bill, payment, order/shipping or appointment is passed on; everything else is skipped
without being read further. Nothing from your mail is ever printed to the (public) log.
"""
import email
import email.policy
import email.utils
import html
import imaplib
import re
import smtplib
from email.message import EmailMessage

KEYWORDS = re.compile(
    r'\b(bill|statement|invoice|amount due|payment|paid|autopay|auto-pay|due date|past due|balance|receipt|renewal|renew|'
    r'subscription|shipped|shipping|delivery|delivered|out for delivery|tracking|package|order|appointment|reservation|'
    r'confirm(ed|ation)|reminder|premium|policy)\b', re.I)
SKIP = re.compile(r'\b(unsubscribe from this newsletter|% off|sale ends|deal of the day|webinar)\b', re.I)


def text_of(msg):
    """Plain text of an email (HTML stripped), max ~3000 chars."""
    parts = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if part.get_content_disposition() == 'attachment' or ctype not in ('text/plain', 'text/html'): continue
        try: body = part.get_content()
        except Exception:
            try: body = part.get_payload(decode=True).decode('utf-8', 'replace')
            except Exception: continue
        if ctype == 'text/html':
            body = re.sub(r'(?is)<(script|style).*?</\1>', ' ', body)
            body = html.unescape(re.sub(r'<[^>]+>', ' ', body))
        parts.append((ctype == 'text/plain', body))
    parts.sort(key=lambda p: not p[0])          # prefer the plain-text part
    text = parts[0][1] if parts else ''
    return re.sub(r'\s+', ' ', text).strip()[:3000]


def links_of(msg, limit=4):
    """A few 'pay / view bill / track' links from the email, for one-tap paying or tracking."""
    out = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() != 'text/html': continue
        try: body = part.get_content()
        except Exception: continue
        for href, label in re.findall(r'(?is)<a[^>]+href="(https://[^"]+)"[^>]*>(.*?)</a>', body):
            label = re.sub(r'<[^>]+>|\s+', ' ', html.unescape(label)).strip()
            if re.search(r'pay|bill|account|track|view|manage|order', label, re.I) and len(href) < 400:
                out.append('%s: %s' % (label[:40], href))
            if len(out) >= limit: return out
    return out


def looks_useful(subject, sender, text):
    blob = '%s %s %s' % (subject, sender, text[:1500])
    return bool(KEYWORDS.search(blob)) and not SKIP.search(subject or '')


def send(address, password, to, subject, body, smtp=smtplib.SMTP_SSL):
    """Send one plain-text email from your Gmail (it also appears in your Gmail 'Sent'). Returns the Message-ID."""
    msg = EmailMessage()
    msg['From'], msg['To'], msg['Subject'] = address, to, subject
    msg['Message-ID'] = email.utils.make_msgid(domain=address.split('@')[-1])
    msg.set_content(body)
    server = smtp('smtp.gmail.com', 465, timeout=30)
    try:
        server.login(address, password)
        server.send_message(msg)
    finally:
        try: server.quit()
        except Exception: pass
    return msg['Message-ID']


def sender_address(sender):
    return (email.utils.parseaddr(sender or '')[1] or '').lower()


def fetch_new(address, password, last_uid, max_msgs=15, imap=imaplib.IMAP4_SSL, always_from=()):
    """(new last_uid, [ {'uid','from','subject','date','text','links'} ]) for useful new mail in the inbox.
    First run (last_uid 0): only remembers where the inbox is, reads nothing old."""
    box = imap('imap.gmail.com', 993)
    try:
        box.login(address, password)
        box.select('INBOX', readonly=True)
        typ, data = box.uid('search', None, 'UID %d:*' % (int(last_uid) + 1))
        uids = [int(u) for u in (data[0] or b'').split() if int(u) > int(last_uid)]
        if not uids: return last_uid, []
        if not int(last_uid): return max(uids), []
        out = []
        for uid in uids[-max_msgs:]:
            typ, got = box.uid('fetch', str(uid), '(BODY.PEEK[]<0.300000>)')
            raw = next((x[1] for x in got if isinstance(x, tuple)), None)
            if not raw: continue
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            subject, sender = str(msg.get('Subject', '')), str(msg.get('From', ''))
            text = text_of(msg)
            if sender_address(sender) in always_from or looks_useful(subject, sender, text):   # replies to your emails always count
                out.append({'uid': uid, 'from': sender[:120], 'subject': subject[:200], 'date': str(msg.get('Date', '')),
                            'text': text, 'links': links_of(msg)})
        return max(uids), out
    finally:
        try: box.logout()
        except Exception: pass
