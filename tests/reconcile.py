"""End-of-suite reconciliation on a V1..latest fresh demo. V4's payment predates the outbox."""
import time
from common import db

deadline=time.monotonic()+60
while db("SELECT COUNT(*) FROM sale_events WHERE status<>'DONE'")!='0':
    assert time.monotonic()<deadline,'outbox failed to drain'
    time.sleep(.5)

checks={
    'redemption decisions':"""SELECT COUNT(*) FROM visits v JOIN cards c ON c.id=v.card_id
        JOIN orders o ON o.id=c.order_id LEFT JOIN redemption_attempts a ON a.visit_id=v.id
        WHERE a.visit_id IS NULL OR a.cancelled OR a.rejection IS NOT NULL OR a.request_id<>v.request_id
           OR a.operator_id<>v.operator_id OR a.card_id<>v.card_id OR a.shop_id<>v.shop_id OR v.member_id<>o.member_id""",
    'order/card/member':"""SELECT COUNT(*) FROM orders o LEFT JOIN cards c ON o.id=c.order_id
        JOIN shops s ON s.id=o.shop_id JOIN members m ON m.id=o.member_id
        WHERE c.id IS NULL OR s.org_id<>m.org_id OR NOT EXISTS(SELECT 1 FROM card_scope WHERE card_id=c.id)""",
    'debit/reversal':"""SELECT COUNT(*) FROM cards c JOIN orders o ON c.order_id=o.id LEFT JOIN
        (SELECT card_id,COUNT(*) active,MIN(used_at) activated FROM visits v
         LEFT JOIN reversals r ON r.visit_id=v.id WHERE r.visit_id IS NULL GROUP BY card_id) x ON x.card_id=c.id
        WHERE NOT(c.remaining <=> o.uses-COALESCE(x.active,0)) OR NOT(c.activated_at <=> x.activated)""",
    'ordinary stock':"""SELECT COUNT(*) FROM products p WHERE p.sold<>(
        SELECT COUNT(*) FROM orders o WHERE o.product_id=p.id AND o.campaign_id IS NULL) OR p.sold>p.stock""",
    'campaign stock':"""SELECT COUNT(*) FROM campaigns p WHERE p.sold<>(
        SELECT COUNT(*) FROM orders o WHERE o.campaign_id=p.id) OR p.sold>p.stock""",
    'buyer quota':"""SELECT COUNT(*) FROM (SELECT consumer_id,campaign_id FROM orders WHERE campaign_id IS NOT NULL
        GROUP BY consumer_id,campaign_id HAVING COUNT(*)>MIN(quota_limit)) violations""",
    'outbox/receipt':"""SELECT COUNT(*) FROM orders o WHERE id<>1 AND
        (SELECT COUNT(*) FROM sale_events e JOIN event_receipts r ON r.event_id=e.id
         WHERE e.order_id=o.id AND e.status='DONE')<>2""",
    'outbox clock and routing':"""SELECT COUNT(*) FROM sale_events e JOIN orders o ON e.order_id=o.id
        JOIN event_receipts r ON r.event_id=e.id WHERE e.enqueued_at IS NULL OR e.enqueued_at>r.received_at
        OR e.routing_key<>IF(e.kind='NOTICE',o.consumer_id,o.shop_id)""",
    'notifications':"""SELECT COUNT(*) FROM orders o LEFT JOIN notices n ON n.order_id=o.id
        WHERE o.id<>1 AND (n.id IS NULL OR o.consumer_id<>n.consumer_id)""",
    'projection':"""SELECT COUNT(*) FROM (
        SELECT shop_id,DATE(purchased_at) d,COUNT(*) n,SUM(price) amount FROM orders GROUP BY shop_id,d
        UNION ALL SELECT shop_id,sales_day,-n,-amount FROM daily_sales
        ) x GROUP BY shop_id,d HAVING SUM(n)<>0 OR SUM(amount)<>0""",
}
for title,sql in checks.items():
    result=db(sql)
    assert result==('' if title=='projection' else '0'),(title,result)
    print('PASS',title)
tables=['orders','cards','visits','reversals','sale_events','event_receipts','notices']
print('reconciled',dict(zip(tables,map(int,db('SELECT '+','.join(f'(SELECT COUNT(*) FROM {t})' for t in tables)).split()))))
