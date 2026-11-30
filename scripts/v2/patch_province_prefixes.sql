-- Idempotent Wave B.2 patch: normalize 3 mis-prefixed provinces (Quang Ninh, Bac Ninh, Dong Nai)
-- Only 6 central municipalities (01 Ha Noi, 31 Hai Phong, 46 Hue, 48 Da Nang, 79 Ho Chi Minh, 92 Can Tho)
-- keep the "Thành phố " prefix; all other provinces use "Tỉnh ".
-- Preserves historical city names inside location_aliases.legacy_name_vi.

BEGIN TRANSACTION;

UPDATE admin_units
SET
    name_vi = 'Tỉnh Quảng Ninh',
    name_search_norm = 'tinh quang ninh'
WHERE unit_type = 'province'
  AND code = '22'
  AND (name_vi != 'Tỉnh Quảng Ninh' OR name_search_norm != 'tinh quang ninh');

UPDATE admin_units
SET
    name_vi = 'Tỉnh Bắc Ninh',
    name_search_norm = 'tinh bac ninh'
WHERE unit_type = 'province'
  AND code = '24'
  AND (name_vi != 'Tỉnh Bắc Ninh' OR name_search_norm != 'tinh bac ninh');

UPDATE admin_units
SET
    name_vi = 'Tỉnh Đồng Nai',
    name_search_norm = 'tinh dong nai'
WHERE unit_type = 'province'
  AND code = '75'
  AND (name_vi != 'Tỉnh Đồng Nai' OR name_search_norm != 'tinh dong nai');

UPDATE admin_units
SET name_search_norm = REPLACE(name_search_norm, 'thanh pho quang ninh', 'tinh quang ninh')
WHERE unit_type = 'ward'
  AND parent_province_id IN (SELECT unit_id FROM admin_units WHERE unit_type = 'province' AND code = '22')
  AND name_search_norm LIKE '%thanh pho quang ninh%';

UPDATE admin_units
SET name_search_norm = REPLACE(name_search_norm, 'thanh pho bac ninh', 'tinh bac ninh')
WHERE unit_type = 'ward'
  AND parent_province_id IN (SELECT unit_id FROM admin_units WHERE unit_type = 'province' AND code = '24')
  AND name_search_norm LIKE '%thanh pho bac ninh%';

UPDATE admin_units
SET name_search_norm = REPLACE(name_search_norm, 'thanh pho dong nai', 'tinh dong nai')
WHERE unit_type = 'ward'
  AND parent_province_id IN (SELECT unit_id FROM admin_units WHERE unit_type = 'province' AND code = '75')
  AND name_search_norm LIKE '%thanh pho dong nai%';

UPDATE location_aliases
SET mapping_note = REPLACE(
    REPLACE(
        REPLACE(mapping_note, 'Thành phố Quảng Ninh', 'Tỉnh Quảng Ninh'),
        'Thành phố Bắc Ninh',
        'Tỉnh Bắc Ninh'
    ),
    'Thành phố Đồng Nai',
    'Tỉnh Đồng Nai'
)
WHERE mapping_note LIKE '%Thành phố Quảng Ninh%'
   OR mapping_note LIKE '%Thành phố Bắc Ninh%'
   OR mapping_note LIKE '%Thành phố Đồng Nai%';

COMMIT;
