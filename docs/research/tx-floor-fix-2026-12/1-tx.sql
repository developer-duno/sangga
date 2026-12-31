-- 재료 1 — 땅이 붙은 2024-01 뒤 거래와 건축물대장 맞대기 재료(2026-12-31 운영 창고에서 돌린 원문 · 읽기 전용).
-- 문장마다 60초를 안 넘게 구 다섯 묶음으로 나눴다. 나온 줄(T|…)을 tx.txt 로 받아 classify.py 에 준다.
set default_transaction_read_only = on;
set statement_timeout = '60s';
\pset format unaligned
\t on
\timing on

\echo == 11110
with t as materialized (
  select t.tx_id, t.pnu, t.sigungu_code as sgg, t.tx_type, t.floor_no as f, t.bld_area_m2 as a, t.contract_ym as ym,
         t.contract_day as dd, t.main_use, t.is_share, t.unit_price, t.build_year
  from transaction t
  where t.pnu is not null and t.contract_ym >= '202401'
    and t.sigungu_code in (select o.sigungu_code from mv_open_sigungu o)
    and t.sigungu_code between '11110' and '11290'
),
p as materialized (select distinct pnu from t where tx_type = '집합' and f > 0),
u as materialized (
  select u.pnu, u.bld_id, u.floor_no as lf, u.excl_area_m2 as a,
         (regexp_match(regexp_replace(u.ho, '\s+|호\s*$', '', 'g'), '(\d{1,3})\d{2}$'))[1]::int as lead
  from p join unit u on u.pnu = p.pnu
),
ut as materialized (select pnu, max(lf) filter (where lf between 1 and 98) as u_top, count(*) as n_unit from u group by 1),
tp as materialized (
  select p.pnu,
         (select max(x.floor_no) from building_floor x where x.pnu = p.pnu and x.floor_no between 1 and 98) as bf_top,
         (select max(b.ground_floors) from building b where b.pnu = p.pnu) as gf_top,
         (select count(*) from building b where b.pnu = p.pnu) as n_bld
  from p
),
g as materialized (select distinct pnu, f, a from t where tx_type = '집합' and f > 0),
m as materialized (
  select g.pnu, g.f, g.a,
         count(*) filter (where u.lead = g.f)                                   as n_lead,
         count(*) filter (where u.lead = g.f and u.lf is null)                  as lead_null,
         string_agg(distinct u.lf::text, ',') filter (where u.lead = g.f)       as lead_floors,
         count(*) filter (where u.lead = g.f and u.a = g.a)                     as n_k,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.lead = g.f and u.a = g.a) as k_floors,
         count(distinct u.bld_id) filter (where u.lead = g.f and u.a = g.a)     as k_blds,
         min(u.bld_id) filter (where u.lead = g.f and u.a = g.a)                as k_bld,
         count(*) filter (where u.a = g.a)                                      as n_same,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.a = g.a) as same_floors
  from g join u on u.pnu = g.pnu and (u.lead = g.f or u.a = g.a)
  group by 1, 2, 3
)
select 'T|' || t.tx_id || '|' || t.pnu || '|' || t.sgg || '|' || coalesce(t.tx_type, '') || '|' || coalesce(t.f::text, '') || '|' ||
       coalesce(t.a::text, '') || '|' || t.ym || '|' || coalesce(t.dd::text, '') || '|' || coalesce(t.main_use, '') || '|' ||
       t.is_share::text || '|' || coalesce(round(t.unit_price)::text, '') || '|' || coalesce(t.build_year::text, '') || '|' ||
       coalesce(tp.bf_top::text, '') || '|' || coalesce(tp.gf_top::text, '') || '|' || coalesce(ut.u_top::text, '') || '|' ||
       coalesce(tp.n_bld::text, '') || '|' || coalesce(ut.n_unit::text, '') || '|' ||
       coalesce(m.n_lead::text, '') || '|' || coalesce(m.lead_null::text, '') || '|' || coalesce(m.lead_floors, '') || '|' ||
       coalesce(m.n_k::text, '') || '|' || coalesce(m.k_floors, '') || '|' || coalesce(m.k_blds::text, '') || '|' || coalesce(m.k_bld, '') || '|' ||
       coalesce(m.n_same::text, '') || '|' || coalesce(m.same_floors, '') as line
from t
left join tp on tp.pnu = t.pnu
left join ut on ut.pnu = t.pnu
left join m  on m.pnu = t.pnu and m.f = t.f and m.a = t.a and t.tx_type = '집합';

\echo == 11305
with t as materialized (
  select t.tx_id, t.pnu, t.sigungu_code as sgg, t.tx_type, t.floor_no as f, t.bld_area_m2 as a, t.contract_ym as ym,
         t.contract_day as dd, t.main_use, t.is_share, t.unit_price, t.build_year
  from transaction t
  where t.pnu is not null and t.contract_ym >= '202401'
    and t.sigungu_code in (select o.sigungu_code from mv_open_sigungu o)
    and t.sigungu_code between '11305' and '11500'
),
p as materialized (select distinct pnu from t where tx_type = '집합' and f > 0),
u as materialized (
  select u.pnu, u.bld_id, u.floor_no as lf, u.excl_area_m2 as a,
         (regexp_match(regexp_replace(u.ho, '\s+|호\s*$', '', 'g'), '(\d{1,3})\d{2}$'))[1]::int as lead
  from p join unit u on u.pnu = p.pnu
),
ut as materialized (select pnu, max(lf) filter (where lf between 1 and 98) as u_top, count(*) as n_unit from u group by 1),
tp as materialized (
  select p.pnu,
         (select max(x.floor_no) from building_floor x where x.pnu = p.pnu and x.floor_no between 1 and 98) as bf_top,
         (select max(b.ground_floors) from building b where b.pnu = p.pnu) as gf_top,
         (select count(*) from building b where b.pnu = p.pnu) as n_bld
  from p
),
g as materialized (select distinct pnu, f, a from t where tx_type = '집합' and f > 0),
m as materialized (
  select g.pnu, g.f, g.a,
         count(*) filter (where u.lead = g.f)                                   as n_lead,
         count(*) filter (where u.lead = g.f and u.lf is null)                  as lead_null,
         string_agg(distinct u.lf::text, ',') filter (where u.lead = g.f)       as lead_floors,
         count(*) filter (where u.lead = g.f and u.a = g.a)                     as n_k,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.lead = g.f and u.a = g.a) as k_floors,
         count(distinct u.bld_id) filter (where u.lead = g.f and u.a = g.a)     as k_blds,
         min(u.bld_id) filter (where u.lead = g.f and u.a = g.a)                as k_bld,
         count(*) filter (where u.a = g.a)                                      as n_same,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.a = g.a) as same_floors
  from g join u on u.pnu = g.pnu and (u.lead = g.f or u.a = g.a)
  group by 1, 2, 3
)
select 'T|' || t.tx_id || '|' || t.pnu || '|' || t.sgg || '|' || coalesce(t.tx_type, '') || '|' || coalesce(t.f::text, '') || '|' ||
       coalesce(t.a::text, '') || '|' || t.ym || '|' || coalesce(t.dd::text, '') || '|' || coalesce(t.main_use, '') || '|' ||
       t.is_share::text || '|' || coalesce(round(t.unit_price)::text, '') || '|' || coalesce(t.build_year::text, '') || '|' ||
       coalesce(tp.bf_top::text, '') || '|' || coalesce(tp.gf_top::text, '') || '|' || coalesce(ut.u_top::text, '') || '|' ||
       coalesce(tp.n_bld::text, '') || '|' || coalesce(ut.n_unit::text, '') || '|' ||
       coalesce(m.n_lead::text, '') || '|' || coalesce(m.lead_null::text, '') || '|' || coalesce(m.lead_floors, '') || '|' ||
       coalesce(m.n_k::text, '') || '|' || coalesce(m.k_floors, '') || '|' || coalesce(m.k_blds::text, '') || '|' || coalesce(m.k_bld, '') || '|' ||
       coalesce(m.n_same::text, '') || '|' || coalesce(m.same_floors, '') as line
from t
left join tp on tp.pnu = t.pnu
left join ut on ut.pnu = t.pnu
left join m  on m.pnu = t.pnu and m.f = t.f and m.a = t.a and t.tx_type = '집합';

\echo == 11530
with t as materialized (
  select t.tx_id, t.pnu, t.sigungu_code as sgg, t.tx_type, t.floor_no as f, t.bld_area_m2 as a, t.contract_ym as ym,
         t.contract_day as dd, t.main_use, t.is_share, t.unit_price, t.build_year
  from transaction t
  where t.pnu is not null and t.contract_ym >= '202401'
    and t.sigungu_code in (select o.sigungu_code from mv_open_sigungu o)
    and t.sigungu_code between '11530' and '11620'
),
p as materialized (select distinct pnu from t where tx_type = '집합' and f > 0),
u as materialized (
  select u.pnu, u.bld_id, u.floor_no as lf, u.excl_area_m2 as a,
         (regexp_match(regexp_replace(u.ho, '\s+|호\s*$', '', 'g'), '(\d{1,3})\d{2}$'))[1]::int as lead
  from p join unit u on u.pnu = p.pnu
),
ut as materialized (select pnu, max(lf) filter (where lf between 1 and 98) as u_top, count(*) as n_unit from u group by 1),
tp as materialized (
  select p.pnu,
         (select max(x.floor_no) from building_floor x where x.pnu = p.pnu and x.floor_no between 1 and 98) as bf_top,
         (select max(b.ground_floors) from building b where b.pnu = p.pnu) as gf_top,
         (select count(*) from building b where b.pnu = p.pnu) as n_bld
  from p
),
g as materialized (select distinct pnu, f, a from t where tx_type = '집합' and f > 0),
m as materialized (
  select g.pnu, g.f, g.a,
         count(*) filter (where u.lead = g.f)                                   as n_lead,
         count(*) filter (where u.lead = g.f and u.lf is null)                  as lead_null,
         string_agg(distinct u.lf::text, ',') filter (where u.lead = g.f)       as lead_floors,
         count(*) filter (where u.lead = g.f and u.a = g.a)                     as n_k,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.lead = g.f and u.a = g.a) as k_floors,
         count(distinct u.bld_id) filter (where u.lead = g.f and u.a = g.a)     as k_blds,
         min(u.bld_id) filter (where u.lead = g.f and u.a = g.a)                as k_bld,
         count(*) filter (where u.a = g.a)                                      as n_same,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.a = g.a) as same_floors
  from g join u on u.pnu = g.pnu and (u.lead = g.f or u.a = g.a)
  group by 1, 2, 3
)
select 'T|' || t.tx_id || '|' || t.pnu || '|' || t.sgg || '|' || coalesce(t.tx_type, '') || '|' || coalesce(t.f::text, '') || '|' ||
       coalesce(t.a::text, '') || '|' || t.ym || '|' || coalesce(t.dd::text, '') || '|' || coalesce(t.main_use, '') || '|' ||
       t.is_share::text || '|' || coalesce(round(t.unit_price)::text, '') || '|' || coalesce(t.build_year::text, '') || '|' ||
       coalesce(tp.bf_top::text, '') || '|' || coalesce(tp.gf_top::text, '') || '|' || coalesce(ut.u_top::text, '') || '|' ||
       coalesce(tp.n_bld::text, '') || '|' || coalesce(ut.n_unit::text, '') || '|' ||
       coalesce(m.n_lead::text, '') || '|' || coalesce(m.lead_null::text, '') || '|' || coalesce(m.lead_floors, '') || '|' ||
       coalesce(m.n_k::text, '') || '|' || coalesce(m.k_floors, '') || '|' || coalesce(m.k_blds::text, '') || '|' || coalesce(m.k_bld, '') || '|' ||
       coalesce(m.n_same::text, '') || '|' || coalesce(m.same_floors, '') as line
from t
left join tp on tp.pnu = t.pnu
left join ut on ut.pnu = t.pnu
left join m  on m.pnu = t.pnu and m.f = t.f and m.a = t.a and t.tx_type = '집합';
\echo == 11650
with t as materialized (
  select t.tx_id, t.pnu, t.sigungu_code as sgg, t.tx_type, t.floor_no as f, t.bld_area_m2 as a, t.contract_ym as ym,
         t.contract_day as dd, t.main_use, t.is_share, t.unit_price, t.build_year
  from transaction t
  where t.pnu is not null and t.contract_ym >= '202401'
    and t.sigungu_code in (select o.sigungu_code from mv_open_sigungu o)
    and t.sigungu_code between '11650' and '11740'
),
p as materialized (select distinct pnu from t where tx_type = '집합' and f > 0),
u as materialized (
  select u.pnu, u.bld_id, u.floor_no as lf, u.excl_area_m2 as a,
         (regexp_match(regexp_replace(u.ho, '\s+|호\s*$', '', 'g'), '(\d{1,3})\d{2}$'))[1]::int as lead
  from p join unit u on u.pnu = p.pnu
),
ut as materialized (select pnu, max(lf) filter (where lf between 1 and 98) as u_top, count(*) as n_unit from u group by 1),
tp as materialized (
  select p.pnu,
         (select max(x.floor_no) from building_floor x where x.pnu = p.pnu and x.floor_no between 1 and 98) as bf_top,
         (select max(b.ground_floors) from building b where b.pnu = p.pnu) as gf_top,
         (select count(*) from building b where b.pnu = p.pnu) as n_bld
  from p
),
g as materialized (select distinct pnu, f, a from t where tx_type = '집합' and f > 0),
m as materialized (
  select g.pnu, g.f, g.a,
         count(*) filter (where u.lead = g.f)                                   as n_lead,
         count(*) filter (where u.lead = g.f and u.lf is null)                  as lead_null,
         string_agg(distinct u.lf::text, ',') filter (where u.lead = g.f)       as lead_floors,
         count(*) filter (where u.lead = g.f and u.a = g.a)                     as n_k,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.lead = g.f and u.a = g.a) as k_floors,
         count(distinct u.bld_id) filter (where u.lead = g.f and u.a = g.a)     as k_blds,
         min(u.bld_id) filter (where u.lead = g.f and u.a = g.a)                as k_bld,
         count(*) filter (where u.a = g.a)                                      as n_same,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.a = g.a) as same_floors
  from g join u on u.pnu = g.pnu and (u.lead = g.f or u.a = g.a)
  group by 1, 2, 3
)
select 'T|' || t.tx_id || '|' || t.pnu || '|' || t.sgg || '|' || coalesce(t.tx_type, '') || '|' || coalesce(t.f::text, '') || '|' ||
       coalesce(t.a::text, '') || '|' || t.ym || '|' || coalesce(t.dd::text, '') || '|' || coalesce(t.main_use, '') || '|' ||
       t.is_share::text || '|' || coalesce(round(t.unit_price)::text, '') || '|' || coalesce(t.build_year::text, '') || '|' ||
       coalesce(tp.bf_top::text, '') || '|' || coalesce(tp.gf_top::text, '') || '|' || coalesce(ut.u_top::text, '') || '|' ||
       coalesce(tp.n_bld::text, '') || '|' || coalesce(ut.n_unit::text, '') || '|' ||
       coalesce(m.n_lead::text, '') || '|' || coalesce(m.lead_null::text, '') || '|' || coalesce(m.lead_floors, '') || '|' ||
       coalesce(m.n_k::text, '') || '|' || coalesce(m.k_floors, '') || '|' || coalesce(m.k_blds::text, '') || '|' || coalesce(m.k_bld, '') || '|' ||
       coalesce(m.n_same::text, '') || '|' || coalesce(m.same_floors, '') as line
from t
left join tp on tp.pnu = t.pnu
left join ut on ut.pnu = t.pnu
left join m  on m.pnu = t.pnu and m.f = t.f and m.a = t.a and t.tx_type = '집합';

\echo == 30110
with t as materialized (
  select t.tx_id, t.pnu, t.sigungu_code as sgg, t.tx_type, t.floor_no as f, t.bld_area_m2 as a, t.contract_ym as ym,
         t.contract_day as dd, t.main_use, t.is_share, t.unit_price, t.build_year
  from transaction t
  where t.pnu is not null and t.contract_ym >= '202401'
    and t.sigungu_code in (select o.sigungu_code from mv_open_sigungu o)
    and t.sigungu_code between '30110' and '30230'
),
p as materialized (select distinct pnu from t where tx_type = '집합' and f > 0),
u as materialized (
  select u.pnu, u.bld_id, u.floor_no as lf, u.excl_area_m2 as a,
         (regexp_match(regexp_replace(u.ho, '\s+|호\s*$', '', 'g'), '(\d{1,3})\d{2}$'))[1]::int as lead
  from p join unit u on u.pnu = p.pnu
),
ut as materialized (select pnu, max(lf) filter (where lf between 1 and 98) as u_top, count(*) as n_unit from u group by 1),
tp as materialized (
  select p.pnu,
         (select max(x.floor_no) from building_floor x where x.pnu = p.pnu and x.floor_no between 1 and 98) as bf_top,
         (select max(b.ground_floors) from building b where b.pnu = p.pnu) as gf_top,
         (select count(*) from building b where b.pnu = p.pnu) as n_bld
  from p
),
g as materialized (select distinct pnu, f, a from t where tx_type = '집합' and f > 0),
m as materialized (
  select g.pnu, g.f, g.a,
         count(*) filter (where u.lead = g.f)                                   as n_lead,
         count(*) filter (where u.lead = g.f and u.lf is null)                  as lead_null,
         string_agg(distinct u.lf::text, ',') filter (where u.lead = g.f)       as lead_floors,
         count(*) filter (where u.lead = g.f and u.a = g.a)                     as n_k,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.lead = g.f and u.a = g.a) as k_floors,
         count(distinct u.bld_id) filter (where u.lead = g.f and u.a = g.a)     as k_blds,
         min(u.bld_id) filter (where u.lead = g.f and u.a = g.a)                as k_bld,
         count(*) filter (where u.a = g.a)                                      as n_same,
         string_agg(distinct coalesce(u.lf::text, 'N'), ',') filter (where u.a = g.a) as same_floors
  from g join u on u.pnu = g.pnu and (u.lead = g.f or u.a = g.a)
  group by 1, 2, 3
)
select 'T|' || t.tx_id || '|' || t.pnu || '|' || t.sgg || '|' || coalesce(t.tx_type, '') || '|' || coalesce(t.f::text, '') || '|' ||
       coalesce(t.a::text, '') || '|' || t.ym || '|' || coalesce(t.dd::text, '') || '|' || coalesce(t.main_use, '') || '|' ||
       t.is_share::text || '|' || coalesce(round(t.unit_price)::text, '') || '|' || coalesce(t.build_year::text, '') || '|' ||
       coalesce(tp.bf_top::text, '') || '|' || coalesce(tp.gf_top::text, '') || '|' || coalesce(ut.u_top::text, '') || '|' ||
       coalesce(tp.n_bld::text, '') || '|' || coalesce(ut.n_unit::text, '') || '|' ||
       coalesce(m.n_lead::text, '') || '|' || coalesce(m.lead_null::text, '') || '|' || coalesce(m.lead_floors, '') || '|' ||
       coalesce(m.n_k::text, '') || '|' || coalesce(m.k_floors, '') || '|' || coalesce(m.k_blds::text, '') || '|' || coalesce(m.k_bld, '') || '|' ||
       coalesce(m.n_same::text, '') || '|' || coalesce(m.same_floors, '') as line
from t
left join tp on tp.pnu = t.pnu
left join ut on ut.pnu = t.pnu
left join m  on m.pnu = t.pnu and m.f = t.f and m.a = t.a and t.tx_type = '집합';
