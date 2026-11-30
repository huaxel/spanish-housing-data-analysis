select n.geo, n.pais, n.anyo, n.terminadas, n.alcance, e.poblacion_enero, e.poblacion_enero_flag,
       n.terminadas * 1000.0 / nullif(e.poblacion_enero, 0) as terminadas_por_mil
from terminadas_nacionales n
left join pais_anyo e using (geo, anyo)
order by n.anyo, n.pais
