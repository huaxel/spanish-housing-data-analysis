-- Censo 2021 non-primary stock split into tourist-registered and residual,
-- against the 2025 valuation price, per province.
--
-- Denominator trap: `share_no_principal` is non-primary over TOTAL stock, but
-- `share_turistica_no_princ` is tourist-registered over NON-PRIMARY stock.
-- Both series below are shares of total stock, so the split multiplies them and
-- the pair sums to the non-primary share. Comparing the two published ratios
-- directly makes tourist stock look like it exceeds non-primary stock.
--
-- Joining dim_territorio keeps the 50 provinces of the audited cross-section:
-- it also carries a combined '51+52' Ceuta y Melilla row, which the census
-- province table reports as two separate codes and the correlation excludes.
with base as (
    select m.cpro,
           m.provincia,
           m.share_no_principal as np,
           m.share_turistica_no_princ as tr,
           m.eur_m2_libre as price
    from mart_provincia_anual m
    join dim_territorio t on t.cpro = m.cpro
    where m.anyo = 2025
      and t.cpro not like '%+%'
      and m.share_no_principal is not null
      and m.share_turistica_no_princ is not null
      and m.eur_m2_libre is not null
)
select cpro,
       provincia,
       'Turística' as uso,
       100.0 * np * tr as pct,
       price
from base
union all
select cpro,
       provincia,
       'Resto no principal' as uso,
       100.0 * np * (1 - tr) as pct,
       price
from base
order by uso, pct desc
