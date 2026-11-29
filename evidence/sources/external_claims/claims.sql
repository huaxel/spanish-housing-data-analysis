select id, outlet, url, quote, proposition, verdict, checks_passed,
       n_checks, n_passed, series, unverifiable_reason
from claims
order by outlet, id
