select p.geo, p.pais, p.anyo, t.orden, t.serie, t.cuota_pct, t.cuota_flag,
       t.sobrecarga_pct, t.sobrecarga_flag, t.cuota_pct * t.sobrecarga_pct / 100 as aporte_pp,
       p.sobrecarga_total_pct, p.sobrecarga_total_pct_flag
from pais_anyo p
cross join lateral (values
    (1, 'Propiedad con préstamo', poblacion_propiedad_prestamo_pct, poblacion_propiedad_prestamo_pct_flag,
     sobrecarga_propiedad_prestamo_pct, sobrecarga_propiedad_prestamo_pct_flag),
    (2, 'Propiedad sin préstamo', poblacion_propiedad_sin_prestamo_pct, poblacion_propiedad_sin_prestamo_pct_flag,
     sobrecarga_propiedad_sin_prestamo_pct, sobrecarga_propiedad_sin_prestamo_pct_flag),
    (3, 'Alquiler de mercado', poblacion_alquiler_mercado_pct, poblacion_alquiler_mercado_pct_flag,
     sobrecarga_alquiler_mercado_pct, sobrecarga_alquiler_mercado_pct_flag),
    (4, 'Alquiler reducido o gratuito', poblacion_alquiler_reducido_pct, poblacion_alquiler_reducido_pct_flag,
     sobrecarga_alquiler_reducido_pct, sobrecarga_alquiler_reducido_pct_flag)
) as t(orden, serie, cuota_pct, cuota_flag, sobrecarga_pct, sobrecarga_flag)
