# 천체 사진·별자리 자료 출처

`scripts/fetch_sky_assets.py` 가 받아 `frontend/img/sky/`, `frontend/data/` 에 저장한다. 화면에서는 썸네일(가로 400px)만 쓴다.
저작자·라이선스는 위키미디어 공용 메타데이터에서 그대로 가져왔고, 자유 라이선스가 아닌 이미지는 받지 않는다.

## 사진 (위키미디어 공용 — 영어 위키백과 문서 대표 이미지)

| 대상 | 파일 | 저작자 | 라이선스 |
|---|---|---|---|
| 수성 | [Mercury in true color.jpg](https://commons.wikimedia.org/wiki/File:Mercury_in_true_color.jpg) | NASA/Johns Hopkins University Applied Physics Laboratory/Arizona State University/Carnegie Institution of Washington | Public domain |
| 금성 | [Venus from Mariner 10.jpg](https://commons.wikimedia.org/wiki/File:Venus_from_Mariner_10.jpg) | NASA/JPL-Caltech | Public domain |
| 화성 | [Mars - August 30 2021 - Flickr - Kevin M. Gill.png](https://commons.wikimedia.org/wiki/File:Mars_-_August_30_2021_-_Flickr_-_Kevin_M._Gill.png) | Kevin Gill from Los Angeles, CA, United States | CC BY 2.0 |
| 목성 | [Jupiter OPAL 2024.png](https://commons.wikimedia.org/wiki/File:Jupiter_OPAL_2024.png) | NASA/STSCI (S.T.A.R.S) | Public domain |
| 토성 | [Saturn global view from Cassini, rings open Better Colour.png](https://commons.wikimedia.org/wiki/File:Saturn_global_view_from_Cassini,_rings_open_Better_Colour.png) | NASA / JPL-Caltech / SSI / color composite by Gordan Ugarkovic | Public domain |
| 천왕성 | [Uranus Voyager2 color calibrated.png](https://commons.wikimedia.org/wiki/File:Uranus_Voyager2_color_calibrated.png) | Ardenau4 | CC0 |
| 달 | [FullMoon2010.jpg](https://commons.wikimedia.org/wiki/File:FullMoon2010.jpg) | Gregory H. Revera | CC BY-SA 3.0 |
| 플레이아데스 성단 | [Pleiades large.jpg](https://commons.wikimedia.org/wiki/File:Pleiades_large.jpg) | NASA, ESA, AURA/Caltech, Palomar Observatory The science team consists of: D. Soderblom and E. Nelan (STScI), F. Benedic | Public domain |
| 안드로메다 은하 | [M31-Andromede-16-09-2023-Hamois.jpg](https://commons.wikimedia.org/wiki/File:M31-Andromede-16-09-2023-Hamois.jpg) | Lviatour | CC BY-SA 2.5 |
| 오리온 대성운 | [Orion Nebula - Hubble 2006 mosaic 18000.jpg](https://commons.wikimedia.org/wiki/File:Orion_Nebula_-_Hubble_2006_mosaic_18000.jpg) | NASA, ESA, M. Robberto (Space Telescope Science Institute/ESA) and the Hubble Space Telescope Orion Treasury Project Tea | Public domain |
| 페르세우스 이중성단 | [Double Cluster.jpg](https://commons.wikimedia.org/wiki/File:Double_Cluster.jpg) | Genuson | CC BY-SA 3.0 |
| 프레세페 성단 | [M44-Star-Cluster.png](https://commons.wikimedia.org/wiki/File:M44-Star-Cluster.png) | Chuck Ayoub | CC0 |
| 헤르쿨레스 구상성단 | [M13-Globular-Cluster.png](https://commons.wikimedia.org/wiki/File:M13-Globular-Cluster.png) | Chuck Ayoub | CC0 |
| 고리 성운 | [Webb captures detailed beauty of Ring Nebula (NIRCam image) (weic2320b).jpg](https://commons.wikimedia.org/wiki/File:Webb_captures_detailed_beauty_of_Ring_Nebula_(NIRCam_image)_(weic2320b).jpg) | ESA/Webb, NASA, CSA, M. Barlow, N. Cox, R. Wesson | CC BY 4.0 |
| 아령 성운 | [M27 - Noao-m27.jpg](https://commons.wikimedia.org/wiki/File:M27_-_Noao-m27.jpg) | Credit: REU program/NOIRLab/NSF/AURA | CC BY 4.0 |
| 석호 성운 | [VST images the Lagoon Nebula.jpg](https://commons.wikimedia.org/wiki/File:VST_images_the_Lagoon_Nebula.jpg) | ESO/VPHAS+ team | CC BY 4.0 |
| 보데 은하 | [Messier 81 HST.jpg](https://commons.wikimedia.org/wiki/File:Messier_81_HST.jpg) | NASA, ESA and the Hubble Heritage Team (STScI/AURA) | Public domain |
| 은하수 | [ESO-VLT-Laser-phot-33a-07.jpg](https://commons.wikimedia.org/wiki/File:ESO-VLT-Laser-phot-33a-07.jpg) | ESO/ Y. Beletsky | CC BY 4.0 |

## 별자리 선·별 위치

- [d3-celestial](https://github.com/ofrohn/d3-celestial) (Olaf Frohn) — BSD-3-Clause. 별자리 선(`constellations.lines.json`),
  별자리 이름(한국어 포함, `constellations.json`), 별 목록(`stars.6.json`, 6등급까지 5,044개), 은하수 윤곽(`mw.json`, 밝기 5단계).
- 별자리 그림과 하늘 지도는 이 좌표로 화면에서 직접 그린다 (사진 아님).

## 볼거리 설명

- 한국어 위키백과 문서 요약 (REST `page/summary`, CC BY-SA 4.0) — 행성·달·성단·성운·은하·별자리·밝은 별 49개.
  `frontend/data/sky_info.json` 에 문서 제목·링크와 함께 저장하고, 볼거리 상세 화면에 문서 이름·링크·라이선스를 함께 표시한다.
  다시 받기: `python scripts/fetch_sky_assets.py info`
