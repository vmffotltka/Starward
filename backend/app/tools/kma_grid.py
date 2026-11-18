"""위경도 -> 기상청 단기예보 격자(nx, ny) 변환.

기상청 단기예보 조회서비스 활용가이드의 LCC(Lambert Conformal Conic) 변환식을 그대로 옮긴 것.
모델 판단이 필요 없는 계산이므로 Tool 이 아니라 Tool 내부에서 호출하는 순수 함수로 둔다.
"""
import math

RE = 6371.00877   # 지구 반경(km)
GRID = 5.0        # 격자 간격(km)
SLAT1 = 30.0      # 투영 위도1(degree)
SLAT2 = 60.0      # 투영 위도2(degree)
OLON = 126.0      # 기준점 경도(degree)
OLAT = 38.0       # 기준점 위도(degree)
XO = 43           # 기준점 X좌표(GRID)
YO = 136          # 기준점 Y좌표(GRID)


def latlon_to_grid(lat: float, lon: float) -> tuple[int, int]:
    degrad = math.pi / 180.0
    re = RE / GRID
    slat1 = SLAT1 * degrad
    slat2 = SLAT2 * degrad
    olon = OLON * degrad
    olat = OLAT * degrad

    sn = math.tan(math.pi * 0.25 + slat2 * 0.5) / math.tan(math.pi * 0.25 + slat1 * 0.5)
    sn = math.log(math.cos(slat1) / math.cos(slat2)) / math.log(sn)
    sf = math.tan(math.pi * 0.25 + slat1 * 0.5)
    sf = math.pow(sf, sn) * math.cos(slat1) / sn
    ro = math.tan(math.pi * 0.25 + olat * 0.5)
    ro = re * sf / math.pow(ro, sn)

    ra = math.tan(math.pi * 0.25 + lat * degrad * 0.5)
    ra = re * sf / math.pow(ra, sn)
    theta = lon * degrad - olon
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= sn

    nx = int(math.floor(ra * math.sin(theta) + XO + 0.5))
    ny = int(math.floor(ro - ra * math.cos(theta) + YO + 0.5))
    return nx, ny


if __name__ == "__main__":
    # 서울시청 -> (60, 127) 이 나와야 정상
    print(latlon_to_grid(37.5665, 126.9780))
