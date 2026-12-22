"""Offline plans and native-cell inspection. No authentication or network I/O."""
import math

SITES = {'st-johns': (47.56, -52.71), 'whitbourne': (47.42, -53.55)}
PRODUCTS = {
    'daily': ('NASA/VIIRS/002/VNP46A2', ('DNB_BRDF_Corrected_NTL', 'Gap_Filled_DNB_BRDF_Corrected_NTL', 'Latest_High_Quality_Retrieval', 'Mandatory_Quality_Flag', 'Snow_Flag', 'QF_Cloud_Mask')),
    'monthly': ('NOAA/VIIRS/DNB/MONTHLY_V1/VCMCFG', ('avg_rad', 'cf_cvg')),
    'annual': ('NOAA/VIIRS/DNB/ANNUAL_V22', ('median_masked', 'cf_cvg', 'cvg')),
}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def bearing(site, latitude, longitude):
    if site not in SITES or not finite(latitude) or not finite(longitude) or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError('invalid location')
    lat, lon = SITES[site]
    if (latitude, longitude) == (lat, lon):
        return None
    p, q = map(math.radians, (lat, latitude))
    delta = math.radians(longitude-lon)
    return math.degrees(math.atan2(math.sin(delta)*math.cos(q), math.cos(p)*math.sin(q)-math.sin(p)*math.cos(q)*math.cos(delta))) % 360


def in_sector(angle, center, half_width=30):
    if not all(finite(x) for x in (angle, center, half_width)) or not 0 <= angle < 360 or not 0 <= center < 360 or not 0 < half_width <= 180:
        raise ValueError('invalid bearing sector')
    return abs((angle-center+180) % 360-180) <= half_width


def inspect(product, values, masks):
    """Preserve source values and each band mask without inferring missing age."""
    bands = PRODUCTS[product][1]
    if set(values) != set(bands) or set(masks) != set(bands):
        raise ValueError('incomplete native bands')
    for band in bands:
        if type(masks[band]) is not bool or (masks[band] and not finite(values[band])):
            raise ValueError('invalid native value or mask')
    result = dict(values=dict(values), masks=dict(masks), age_days=None, usable=False)
    if product == 'daily':
        age = values['Latest_High_Quality_Retrieval']
        if masks['Latest_High_Quality_Retrieval'] and finite(age) and age == int(age) and 0 <= age < 255:
            result['age_days'] = age
        result['quality_interpretation'] = 'pending-native-metadata'
    else:
        count = values['cf_cvg']
        result['usable'] = all(masks.values()) and finite(count) and count > 0 and count == int(count)
    return result


if __name__ == '__main__':
    for name, (collection, bands) in PRODUCTS.items():
        print(name, collection, ','.join(bands))
