# 출처와 라이선스

이 저장소의 코드는 MIT 라이선스(LICENSE)를 따른다. 아래 자료는 각 출처의 조건을 따른다.

## 데이터

Food.com Recipes and Interactions (Kaggle 공개, UCSD McAuley 연구실 수집)

- B. P. Majumder, S. Li, J. Ni, J. McAuley. Generating Personalized Recipes from Historical User Preferences. EMNLP-IJCNLP 2019, pp. 5976-5982. https://aclanthology.org/D19-1613/
- 원본 CSV(RAW_interactions.csv, RAW_recipes.csv)는 저장소에 넣지 않았다. 데이터셋 페이지에서 받아 쓰고, 그 페이지의 이용 조건을 따른다.
- docs/data에는 학습 결과에서 뽑은 값만 담았다: 레시피 번호·이름·조리 시간·단계 수·재료 문자열·태그 번호, 레시피별 평가 수, 학습된 모델 값(ALS 요인, IDF), 학습 사용자 6,000명의 ALS 요인과 최근에 좋아한 레시피 번호(사용자 번호는 빼고 가상 인물과 짝지음). 리뷰 본문과 조리 단계 본문은 담지 않았다.
- results/user_table.csv와 results/tree_oof_ndcg.csv는 데이터셋의 익명 사용자 번호별 평가 지표다.
- 레시피 원문에 대한 권리는 Food.com과 작성자에게 있다. 데모의 레시피 이름은 Food.com 원문 페이지로 연결한다.

## 웹 데모에 포함하거나 불러오는 자료

- 식재료 아이콘(docs/icons): Microsoft Fluent Emoji, Flat 스타일. MIT License. https://github.com/microsoft/fluentui-emoji
- 가상 인물(docs/data/people.json의 이름, 나이, 성별, 지역, 직업, 음식 취향 문장): NVIDIA Nemotron-Personas-Korea. CC BY 4.0. https://huggingface.co/datasets/nvidia/Nemotron-Personas-Korea . 첫 번째 파일의 인물 가운데 6,000명을 골라 음식 취향 문장의 첫 문장만 줄여 썼다.
- 글꼴: Pretendard 1.3.9를 jsDelivr CDN에서 불러온다(저장소에는 넣지 않음). SIL Open Font License 1.1. https://github.com/orioncactus/pretendard
