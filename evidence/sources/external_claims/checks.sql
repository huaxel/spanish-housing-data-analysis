select claim_id, kind, label, claimed, tol, pinned, ok
from checks
order by claim_id, kind, label
