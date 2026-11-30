-- Symmetric two-factor accounting; do not compare endpoints across a break.
with extremos as (
    select geo, min(anyo) as desde, max(anyo) as hasta,
           first(poblacion_alquiler_mercado_pct order by anyo) as cuota_inicio,
           last(poblacion_alquiler_mercado_pct order by anyo) as cuota_fin,
           first(sobrecarga_alquiler_mercado_pct order by anyo) as tasa_inicio,
           last(sobrecarga_alquiler_mercado_pct order by anyo) as tasa_fin,
           first(exposicion_alquiler_mercado_pct order by anyo) as exposicion_inicio,
           last(exposicion_alquiler_mercado_pct order by anyo) as exposicion_fin,
           max(anyo) filter (
               where contains(coalesce(poblacion_alquiler_mercado_pct_flag, ''), 'b')
                  or contains(coalesce(sobrecarga_alquiler_mercado_pct_flag, ''), 'b')
           ) as ultima_ruptura
    from pais_anyo group by geo
)
select geo, desde, hasta, cuota_inicio, cuota_fin, tasa_inicio, tasa_fin,
       exposicion_inicio, exposicion_fin,
       (cuota_fin - cuota_inicio) * (tasa_inicio + tasa_fin) / 200 as componente_cuota_pp,
       (tasa_fin - tasa_inicio) * (cuota_inicio + cuota_fin) / 200 as componente_tasa_pp
from extremos
where desde < hasta and exposicion_inicio is not null and exposicion_fin is not null
  and (ultima_ruptura is null or ultima_ruptura = desde)
order by geo
