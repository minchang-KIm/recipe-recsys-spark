# -*- coding: utf-8 -*-
"""데모 화면에 보이는 한국어 이름: KMeans 군집 40개(18_recipe_text.py 결과의 대표 단어를 보고 붙임)와 자주 나오는 Food.com 태그."""

CLUSTER_KO = {
    0: "초콜릿·푸딩 디저트", 1: "간장·아시아식 볶음", 2: "치즈·샌드위치·애피타이저", 3: "브라우니·바 쿠키", 4: "이스트 빵",
    5: "버거·패티", 6: "생선 필레", 7: "팬케이크·와플", 8: "소스·양념", 9: "수프·스튜",
    10: "파이·치즈케이크", 11: "감자 요리", 12: "다진 소고기 요리", 13: "음료·주스", 14: "칵테일",
    15: "제빵기 빵", 16: "사워크라우트·루벤", 17: "달걀·오믈렛 아침", 18: "새우·게", 19: "쿠키",
    20: "닭가슴살 요리", 21: "마요네즈 샐러드·샌드위치", 22: "스무디·셰이크", 23: "돼지고기·로스트", 24: "오븐 캐서롤",
    25: "파스타", 26: "머핀·퀵브레드", 27: "간식·그래놀라", 28: "인도 커리", 29: "케이크",
    30: "슬로쿠커 요리", 31: "반죽·비스킷·롤", 32: "샐러드·드레싱", 33: "닭날개", 34: "바나나 빵·디저트",
    35: "연어·참치", 36: "채소 곁들이(저칼로리)", 37: "딥·스프레드", 38: "사과 디저트", 39: "그릴·바비큐",
}


# 위 이름을 붙일 때 본 군집별 첫 번째 대표 단어. 다른 데이터나 다른 k로 군집하면 번호가 달라지므로
# build_data.py는 군집 결과가 이와 같을 때만 위 이름을 쓰고, 아니면 대표 단어로 이름을 만든다.
CLUSTER_SIG = {
    0: "t:desserts", 1: "w:soy", 2: "w:cheese", 3: "t:bar-cookies", 4: "w:yeast",
    5: "w:patties", 6: "t:fish", 7: "t:pancakes-and-waffles", 8: "t:condiments-etc", 9: "t:soups-stews",
    10: "t:pies-and-tarts", 11: "t:potatoes", 12: "t:ground-beef", 13: "t:beverages", 14: "t:cocktails",
    15: "t:bread-machine", 16: "i:sauerkraut", 17: "t:breakfast", 18: "t:shellfish", 19: "w:cookies",
    20: "t:chicken", 21: "i:mayonnaise", 22: "t:smoothies", 23: "w:pork", 24: "w:casserole",
    25: "t:pasta", 26: "t:quick-breads", 27: "t:snacks", 28: "t:indian", 29: "t:cakes",
    30: "t:crock-pot-slow-cooker", 31: "w:dough", 32: "t:salads", 33: "w:wings", 34: "w:banana",
    35: "t:saltwater-fish", 36: "t:side-dishes", 37: "t:dips", 38: "t:apples", 39: "w:grill",
}

# 데모 화면에서 군집(음식 범주)을 나타내는 아이콘 (docs/icons, Fluent Emoji Flat). 보고서 군집일 때만 쓴다.
CLUSTER_ICON = {
    0: "custard", 1: "shallow_pan_of_food", 2: "sandwich", 3: "chocolate_bar", 4: "bread",
    5: "hamburger", 6: "fish", 7: "pancakes", 8: "jar", 9: "pot_of_food",
    10: "pie", 11: "potato", 12: "taco", 13: "beverage_box", 14: "cocktail_glass",
    15: "baguette_bread", 16: "hot_dog", 17: "cooking", 18: "shrimp", 19: "cookie",
    20: "poultry_leg", 21: "bowl_with_spoon", 22: "cup_with_straw", 23: "bacon", 24: "fondue",
    25: "spaghetti", 26: "cupcake", 27: "peanuts", 28: "curry_rice", 29: "shortcake",
    30: "steaming_bowl", 31: "croissant", 32: "green_salad", 33: "poultry_leg", 34: "banana",
    35: "sushi", 36: "broccoli", 37: "avocado", 38: "red_apple", 39: "meat_on_bone",
}

TAG_KO = {
    "shellfish": "갑각류·조개", "gifts": "선물용", "mexican": "멕시코식", "crock-pot-slow-cooker": "슬로쿠커", "diabetic": "당뇨 식단",
    "finger-food": "핑거푸드", "casseroles": "캐서롤", "no-cook": "불 없이", "rice": "쌀 요리", "grains": "곡물",
    "sandwiches": "샌드위치", "berries": "베리", "gluten-free": "글루텐 프리", "tomatoes": "토마토", "quick-breads": "퀵브레드",
    "sauces": "소스", "tropical-fruit": "열대 과일", "onions": "양파", "saltwater-fish": "바다 생선", "romantic": "로맨틱",
    "egg-free": "달걀 없이", "apples": "사과", "high-calcium": "고칼슘", "food-processor-blender": "믹서", "refrigerator": "냉장",
    "grilling": "그릴", "pies-and-tarts": "파이·타르트", "dips": "딥", "novelty": "이색 요리", "heirloom-historical": "전통 요리",
    "canadian": "캐나다식", "toddler-friendly": "유아용", "kosher": "코셔", "thanksgiving": "추수감사절", "cocktails": "칵테일",
    "shrimp": "새우", "oamc-freezer-make-ahead": "미리 만들어 냉동", "barbecue": "바비큐", "lactose": "유당", "spring": "봄",
    "citrus": "감귤류", "greens": "잎채소", "south-west-pacific": "남서태평양식", "squash": "호박", "southwestern-united-states": "미국 남서부식",
    "bar-cookies": "바 쿠키", "mushrooms": "버섯", "pies": "파이", "peppers": "고추·피망", "brown-bag": "도시락",
    "yeast": "이스트", "drop-cookies": "드롭 쿠키", "carrots": "당근", "midwestern": "미국 중서부식", "african": "아프리카식",
    "australian": "호주식", "from-scratch": "처음부터 직접", "indian": "인도식", "valentines-day": "밸런타인데이", "muffins": "머핀",
    "northeastern-united-states": "미국 북동부식", "turkey": "칠면조", "new-years": "새해", "puddings-and-mousses": "푸딩·무스", "corn": "옥수수",
    "greek": "그리스식", "salad-dressings": "샐러드 드레싱", "candy": "사탕·과자", "easter": "부활절", "independence-day": "독립기념일",
    "copycat": "유명 메뉴 따라하기", "spreads": "스프레드", "pancakes-and-waffles": "팬케이크·와플", "pineapple": "파인애플", "french": "프랑스식",
    "salmon": "연어", "broccoli": "브로콜리", "strawberries": "딸기", "1-day-or-more": "하루 이상", "microwave": "전자레인지",
    "bananas": "바나나", "middle-eastern": "중동식", "savory-sauces": "짭짤한 소스", "chinese": "중국식", "pork-sausage": "돼지고기 소시지",
    "frozen-desserts": "얼린 디저트", "rolls-biscuits": "롤·비스킷", "hand-formed-cookies": "손으로 빚는 쿠키", "spinach": "시금치", "smoothies": "스무디",
    "broil": "브로일", "superbowl": "슈퍼볼", "pitted-fruit": "씨 있는 과일", "central-american": "중미식", "bisques-cream-soups": "크림수프",
    "english": "영국식", "bacon": "베이컨", "coconut": "코코넛", "mixer": "반죽기", "caribbean": "카리브식",
    "lemon": "레몬", "chili": "칠리", "stir-fry": "볶음", "ham": "햄", "spaghetti": "스파게티",
    "chicken-thighs-legs": "닭다리", "stews": "스튜", "pork-chops": "돼지 갈비살", "freezer": "냉동", "camping": "캠핑",
    "elbow-macaroni": "마카로니", "tuna": "참치", "asparagus": "아스파라거스", "lamb-sheep": "양고기", "black-beans": "검은콩",
    "cheesecake": "치즈케이크", "yams-sweet-potatoes": "고구마", "pizza": "피자", "tex-mex": "텍스멕스", "oranges": "오렌지",
    "savory-pies": "식사용 파이", "curries": "커리", "blueberries": "블루베리", "crab": "게", "green-yellow-beans": "그린빈",
    "german": "독일식", "cake-fillings-and-frostings": "케이크 크림", "scandinavian": "북유럽식", "omelets-and-frittatas": "오믈렛·프리타타", "south-american": "남미식",
    "soy-tofu": "콩·두부", "lentils": "렌틸콩", "bread-machine": "제빵기", "long-grain-rice": "장립종 쌀", "marinades-and-rubs": "마리네이드",
    "roast-beef": "로스트비프", "thai": "태국식", "cajun": "케이준", "cobblers-and-crisps": "코블러·크리스프", "pork-loins": "돼지 등심",
    "chick-peas-garbanzos": "병아리콩", "roast": "로스트", "cauliflower": "콜리플라워", "deep-fry": "튀김", "granola-and-porridge": "그래놀라·죽",
    "penne": "펜네", "white-rice": "흰쌀", "steaks": "스테이크", "spanish": "스페인식", "whole-chicken": "통닭",
    "wedding": "결혼식", "raspberries": "라즈베리", "chowders": "차우더", "steak": "스테이크", "coffee-cakes": "커피 케이크",
    "canning": "통조림 만들기", "cooking-mixes": "믹스", "brownies": "브라우니", "punch": "펀치", "freshwater-fish": "민물 생선",
    "lettuces": "상추", "moroccan": "모로코식", "pacific-northwest": "미국 북서부식", "peaches": "복숭아", "rolled-cookies": "밀어 찍는 쿠키",
    "lasagna": "라자냐", "cupcakes": "컵케이크", "creole": "크리올", "sweet-sauces": "달콤한 소스", "japanese": "일본식",
    "st-patricks-day": "성 패트릭의 날", "jams-and-preserves": "잼", "californian": "캘리포니아식", "shakes": "셰이크", "korean": "한국식",
    "vietnamese": "베트남식", "wings": "닭날개", "scallops": "관자", "halloween": "핼러윈", "fudge": "퍼지",
    "melons": "멜론", "salsas": "살사", "irish": "아일랜드식", "gelatin": "젤라틴", "lime": "라임", "mango": "망고",
    "hawaiian": "하와이식", "cod": "대구", "tilapia": "틸라피아", "clams": "조개", "burgers": "버거", "duck": "오리",
    "meatballs": "미트볼", "eggplant": "가지", "avocado": "아보카도", "pumpkin": "호박", "squid": "오징어", "zucchini": "애호박",
    "dairy-free": "유제품 없이", "nut-free": "견과류 없이", "oatmeal": "오트밀", "quiche": "키슈", "pot-pie": "팟파이",
    "ice-cream": "아이스크림", "mashed-potatoes": "으깬 감자", "macaroni-and-cheese": "맥앤치즈", "bok-choys": "청경채",
}
