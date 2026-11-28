-- Censo 2021 use classification against the 2024 SERPAVI rent level, municipal
-- grain. Two separate series, because they are separate census categories:
-- "vacía" is the electricity-consumption indicator, and "uso esporádico" is a
-- second-home category — neither of them is tourist-registered stock, which
-- lives in the tourist-dwelling register (see vut_rent_overlap).
with i as (
    select municipio,
           provincia_cod,
           sum(case when medida = 'Viviendas totales' then valor end) as tot,
           sum(case when medida = 'Viviendas vacías' then valor end) as vac,
           sum(case when medida = 'Viviendas de uso esporádico' then valor end) as esp
    from censo2021_intensidad
    where municipio not ilike 'Resto%'
    group by 1, 2
),
r as (
    select municipio, cpro, rent_eur_m2
    from muni_all
    where anyo = 2024 and rent_eur_m2 is not null
)
select i.municipio, r.rent_eur_m2, 'Vacía' as uso, 100.0 * i.vac / i.tot as pct
from i join r on r.cpro = i.provincia_cod and r.municipio = i.municipio
where i.tot > 0 and i.vac is not null
union all
select i.municipio, r.rent_eur_m2, 'Uso esporádico' as uso, 100.0 * i.esp / i.tot as pct
from i join r on r.cpro = i.provincia_cod and r.municipio = i.municipio
where i.tot > 0 and i.esp is not null
