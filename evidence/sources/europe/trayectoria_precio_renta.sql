-- The mart already nulls base-period changes that cross a constituent break.
with ventana as (
    select max(anyo) - min(anyo) + 1 as n_anyos from pais_anyo
), elegibles as (
    select geo
    from pais_anyo cross join ventana
    group by geo, n_anyos
    having count(*) = n_anyos
       and count(distinct anyo) = n_anyos
       and count(precio_sobre_renta_desde_base_pct) = n_anyos
), series as (
    select p.* from pais_anyo p join elegibles using (geo)
), referencia as (
    select anyo, median(precio_sobre_renta_desde_base_pct) as referencia_pct,
           count(*) as n_referencia,
           string_agg(geo, ', ' order by geo) as codigos_referencia,
           string_agg(pais, ', ' order by pais) as paises_referencia
    from series where geo <> 'ES'
    group by anyo
), espana as (
    select anyo, precio_sobre_renta_desde_base_pct as espana_pct from series where geo = 'ES'
)
select a.anyo, e.espana_pct, r.referencia_pct, e.espana_pct - r.referencia_pct as brecha_pp,
       coalesce(r.n_referencia, 0) as n_referencia, r.codigos_referencia, r.paises_referencia
from (select distinct anyo from pais_anyo) a
left join referencia r using (anyo)
left join espana e using (anyo)
order by a.anyo
