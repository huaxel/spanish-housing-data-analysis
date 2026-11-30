with ventana as (
    select min(anyo) as desde, max(anyo) - min(anyo) + 1 as n_anyos
    from pais_anyo
), elegibles as (
    select geo
    from pais_anyo cross join ventana
    group by geo, desde, n_anyos
    having count(*) = n_anyos and count(distinct anyo) = n_anyos
       and count(precio_desde_base_pct) = n_anyos
       and count(sobrecarga_alquiler_mercado_pct) = n_anyos
       and count(*) filter (
           where anyo > desde and contains(coalesce(sobrecarga_alquiler_mercado_pct_flag, ''), 'b')
       ) = 0
), series as (
    select p.*
    from pais_anyo p join elegibles using (geo)
), referencia as (
    select anyo,
           median(precio_desde_base_pct) as precio_referencia_pct,
           median(sobrecarga_alquiler_mercado_pct) as carga_referencia_pct,
           count(*) as n_referencia,
           string_agg(geo, ', ' order by geo) as codigos_referencia,
           string_agg(pais, ', ' order by pais) as paises_referencia
    from series where geo <> 'ES'
    group by anyo
), espana as (
    select anyo, precio_desde_base_pct as precio_espana_pct,
           sobrecarga_alquiler_mercado_pct as carga_espana_pct
    from series where geo = 'ES'
)
select a.anyo, e.precio_espana_pct, r.precio_referencia_pct,
       e.carga_espana_pct, r.carga_referencia_pct,
       e.carga_espana_pct - r.carga_referencia_pct as brecha_carga_pp,
       coalesce(r.n_referencia, 0) as n_referencia, r.codigos_referencia, r.paises_referencia
from (select distinct anyo from pais_anyo) a
left join referencia r using (anyo)
left join espana e using (anyo)
order by a.anyo
