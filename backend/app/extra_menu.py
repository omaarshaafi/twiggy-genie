"""More restaurants, beside the 120 that came with the brief.

The brief's dataset has eight cuisines, and no city has them all: there is no biryani in Bengaluru. These
restaurants fill the gaps. They are made up, and always come out the same. The brief's own rows are never
changed, and users made by /api/eval/token don't see these, so automated tests run on the brief's data alone.

Each dish is: name | veg, egg or non-veg | spice 0 to 5 | rupees | minutes to cook | allergens | j if Jain-friendly
Allergens: d dairy, e egg, f fish, g gluten, h shellfish, p peanut, s soy, t tree nut
"""

import random
from functools import lru_cache

from app.places import AREAS

_TYPES = {"v": "veg", "e": "egg", "n": "nonveg"}
_ALLERGENS = {
    "d": "dairy", "e": "egg", "f": "fish", "g": "gluten", "h": "shellfish", "p": "peanut", "s": "soy", "t": "tree_nut",
}

# Cuisine: the first words of its restaurants' names, then its menu.
_MENUS: dict[str, tuple[tuple[str, ...], str]] = {
    "Biryani": (("Nawab Handi", "Dum Junction", "Zafran Pot"), """
        Chicken Dum Biryani|n|3|289|22|d
        Hyderabadi Chicken Biryani|n|4|319|24|d
        Chicken Tikka Biryani|n|3|339|24|d
        Lucknowi Chicken Biryani|n|2|329|25|dt
        Kolkata Chicken Biryani|n|2|309|24|de
        Mutton Biryani|n|3|399|28|d
        Mutton Keema Biryani|n|4|379|27|d
        Egg Biryani|e|3|229|20|de
        Prawn Biryani|n|3|399|25|dh
        Fish Biryani|n|3|379|25|df
        Paneer Biryani|v|3|269|21|d
        Veg Dum Biryani|v|2|219|20|d
        Mushroom Biryani|v|3|239|20|d
        Boondi Raita|v|0|69|5|d|j"""),
    "North Indian": (("Tandoor Tales", "Dilli Rasoi"), """
        Butter Chicken|n|2|329|22|dt
        Chicken Tikka Masala|n|3|319|22|dt
        Kadai Chicken|n|4|309|21|d
        Tandoori Chicken|n|3|349|25|d
        Mutton Rogan Josh|n|4|399|28|d
        Paneer Tikka|v|3|259|18|d
        Paneer Butter Masala|v|2|269|18|dt
        Palak Paneer|v|2|249|17|d
        Dal Makhani|v|1|219|16|d
        Dal Tadka|v|2|179|14|
        Chole Bhature|v|3|169|15|dg
        Rajma Chawal|v|2|159|13|
        Butter Naan|v|0|49|8|dg|j
        Garlic Naan|v|0|59|8|dg
        Tandoori Roti|v|0|29|7|g|j"""),
    "South Indian": (("Filter Kaapi House",), """
        Masala Dosa|v|2|119|12|
        Mysore Masala Dosa|v|3|139|13|
        Rava Dosa|v|1|129|13|g
        Ghee Podi Idli|v|3|109|9|d
        Idli Sambar|v|2|89|8|
        Medu Vada|v|2|89|9|
        Onion Uttapam|v|2|129|13|
        Ven Pongal|v|1|119|11|dt
        Bisi Bele Bath|v|3|139|13|dp
        Curd Rice|v|0|99|7|d
        Chicken Chettinad|n|4|289|22|
        Kerala Parotta|v|0|49|9|g|j"""),
    "Andhra": (("Guntur Ghati",), """
        Andhra Chicken Fry|n|5|289|21|
        Gongura Chicken|n|4|299|22|
        Gongura Mutton|n|4|379|27|
        Andhra Prawn Curry|n|4|369|21|h
        Andhra Fish Pulusu|n|4|329|21|f
        Andhra Veg Meals|v|4|199|14|d
        Gutti Vankaya Curry|v|3|189|16|p
        Tomato Pappu|v|2|149|13|
        Pulihora Rice|v|2|129|10|p
        Pesarattu Dosa|v|2|109|12|"""),
    "Kerala": (("Malabar Coast",), """
        Malabar Chicken Biryani|n|3|309|24|dt
        Kerala Fish Curry|n|4|329|21|f
        Fish Pollichathu|n|3|389|24|f
        Prawn Moilee|n|2|379|20|h
        Kerala Chicken Stew|n|1|269|20|
        Kerala Chicken Roast|n|4|289|22|
        Appam Egg Roast|e|2|189|15|e
        Appam Vegetable Stew|v|1|179|15|
        Puttu Kadala Curry|v|2|149|13|
        Kerala Parotta|v|0|49|9|g|j
        Banana Chips|v|0|89|4||j
        Ada Pradhaman Payasam|v|0|119|8|t|j"""),
    "Bengali": (("Howrah Heshel",), """
        Mutton Kosha|n|4|389|27|
        Macher Jhol Fish Curry|n|3|319|20|f
        Chingri Malai Prawn Curry|n|2|389|21|h
        Bengali Fish Fry|n|2|219|15|efg
        Kolkata Chicken Biryani|n|2|299|24|de
        Kolkata Egg Roll|e|2|99|9|eg
        Luchi Aloo Dum|v|2|149|14|g
        Cholar Dal|v|1|149|14|
        Mishti Doi|v|0|79|4|d|j
        Rasgulla|v|0|79|4|d|j
        Sandesh|v|0|99|4|dt|j"""),
    "Gujarati": (("Amdavadi Swad",), """
        Gujarati Thali|v|2|279|17|dgp
        Jain Gujarati Thali|v|1|289|17|dg|j
        Khaman Dhokla|v|1|99|8||j
        Methi Thepla|v|2|109|9|dg|j
        Handvo|v|2|129|12|d
        Undhiyu|v|2|199|17|p
        Khandvi|v|1|119|9|d|j
        Dal Dhokli|v|2|159|15|gp
        Fafda Jalebi|v|1|119|9|g|j
        Kesar Shrikhand|v|0|109|4|dt|j"""),
    "Rajasthani": (("Marwar Mahal",), """
        Dal Baati Churma|v|2|249|19|dg
        Rajasthani Thali|v|3|299|18|dg
        Gatte Curry|v|3|199|16|d
        Ker Sangri|v|3|209|15|
        Pyaaz Kachori|v|3|79|8|g
        Mirchi Vada|v|4|79|8|
        Laal Maas Mutton|n|5|419|28|d
        Rajasthani Chicken Curry|n|4|309|22|d
        Bajra Roti|v|0|39|7||j
        Ghevar|v|0|149|5|dgt|j"""),
    "Maharashtrian": (("Kolhapuri Katta",), """
        Misal Pav|v|4|109|9|g
        Vada Pav|v|3|49|6|gp
        Pav Bhaji|v|3|139|11|dg
        Kolhapuri Chicken|n|5|299|22|t
        Mutton Sukka|n|4|389|27|
        Malvani Fish Thali|n|3|349|21|dfg
        Sabudana Khichdi|v|2|119|10|p
        Kanda Poha|v|1|79|8|p
        Zunka Bhakar|v|3|129|12|
        Thalipeeth|v|2|119|12|dg
        Puran Poli|v|0|99|10|dg|j"""),
    "Goan": (("Panjim Kitchen",), """
        Goan Fish Curry|n|4|329|21|f
        Goan Prawn Curry|n|4|379|21|h
        Goan Crab Curry|n|4|429|24|h
        Chicken Xacuti|n|4|309|22|
        Chicken Cafreal|n|3|309|21|
        Pork Vindaloo|n|4|359|25|
        Recheado Fish Fry|n|4|329|18|f
        Mushroom Xacuti|v|3|229|17|
        Goan Veg Pulao|v|1|179|15|
        Bebinca Cake|e|0|149|4|deg"""),
    "Chinese": (("Wok Street", "Golden Dragon Wok"), """
        Chicken Hakka Noodles|n|2|219|14|egs
        Veg Hakka Noodles|v|2|179|13|gs
        Schezwan Chicken Noodles|n|4|239|14|egs
        Chicken Fried Rice|n|2|219|13|es
        Veg Fried Rice|v|1|169|12|s
        Egg Fried Rice|e|1|189|12|es
        Chilli Chicken|n|4|249|15|egs
        Chicken Manchurian|n|3|249|15|egs
        Dragon Chicken|n|4|269|16|gst
        Kung Pao Chicken|n|4|279|16|ps
        Gobi Manchurian|v|3|189|14|gs
        Honey Chilli Potato|v|3|179|13|gs
        Chilli Paneer|v|3|229|14|dgs
        Veg Spring Rolls|v|1|149|11|gs
        Veg Manchow Soup|v|3|119|9|gs"""),
    "Momos": (("Himalayan Steamer",), """
        Chicken Steamed Momos|n|1|149|12|gs
        Chicken Fried Momos|n|2|169|13|gs
        Chicken Chilli Momos|n|4|189|14|gs
        Tandoori Chicken Momos|n|3|199|15|dg
        Veg Steamed Momos|v|1|119|12|gs
        Veg Fried Momos|v|2|139|13|gs
        Paneer Momos|v|2|149|13|dgs
        Chicken Thukpa|n|2|199|14|gs
        Veg Thukpa|v|2|169|13|gs"""),
    "Italian": (("Napoli Oven", "Basil Trattoria"), """
        Margherita Pizza|v|0|249|15|dg
        Farmhouse Pizza|v|1|319|16|dg
        Paneer Tikka Pizza|v|3|349|17|dg
        Mushroom Pizza|v|1|309|16|dg
        Chicken Tikka Pizza|n|3|379|17|dg
        BBQ Chicken Pizza|n|2|389|17|dgs
        Chicken Pepperoni Pizza|n|2|399|17|dg
        Penne Arrabbiata Pasta|v|3|259|14|g
        Alfredo Pasta|v|0|279|14|dg
        Chicken Alfredo Pasta|n|1|329|16|dg
        Veg Lasagna|v|1|319|19|dg
        Garlic Bread|v|0|129|8|dg
        Tiramisu|e|0|219|4|deg"""),
    "American": (("Smash Burger Garage", "Route Sixty Diner"), """
        Classic Chicken Burger|n|1|179|12|deg
        Crispy Chicken Burger|n|2|199|13|eg
        Spicy Chicken Burger|n|4|209|13|eg
        Mutton Burger|n|2|259|15|deg
        Veg Burger|v|1|139|11|dg
        Aloo Tikki Burger|v|2|99|10|g
        Paneer Cheese Burger|v|2|179|12|dg
        Fried Chicken Bucket|n|2|399|18|eg
        Chicken Wings|n|4|249|15|gs
        Chicken Club Sandwich|n|1|219|10|deg
        Grilled Cheese Sandwich|v|0|149|9|dg
        Chicken Hot Dog|n|1|169|10|g
        French Fries|v|0|109|8|
        Loaded Cheese Fries|v|2|169|10|d"""),
    "Mexican": (("Casa Jalapeno",), """
        Chicken Tacos|n|3|239|12|g
        Bean Tacos|v|2|199|11|
        Chicken Burrito|n|3|269|13|dg
        Paneer Burrito|v|3|249|13|dg
        Mexican Burrito Bowl|v|2|259|12|d
        Chicken Quesadilla|n|2|259|13|dg
        Cheese Quesadilla|v|1|219|12|dg
        Loaded Nachos|v|2|199|9|d
        Chicken Nachos|n|3|249|10|d
        Guacamole Chips|v|1|199|7|
        Churros|e|0|159|9|deg"""),
    "Arabian": (("Souk Grill",), """
        Chicken Shawarma|n|2|149|10|eg
        Chicken Shawarma Plate|n|2|249|13|eg
        Paneer Shawarma|v|2|149|10|dg
        Chicken Mandi|n|2|329|24|t
        Mutton Mandi|n|2|429|28|t
        Al Faham Chicken|n|3|339|24|d
        Falafel Wrap|v|1|149|11|g
        Falafel Hummus Plate|v|1|229|12|g
        Hummus Pita|v|0|179|8|g
        Fattoush Salad|v|0|169|8|g
        Baklava|v|0|179|4|dgt|j
        Kunafa|v|0|229|9|dgt|j"""),
    "Thai": (("Bangkok Basil",), """
        Thai Green Curry Chicken|n|3|339|18|fh
        Thai Green Curry Vegetable|v|3|289|16|
        Thai Red Curry Prawn|n|4|389|18|fh
        Pad Thai Chicken|n|2|319|15|efps
        Pad Thai Tofu|v|2|289|14|ps
        Thai Basil Chicken|n|4|309|15|fs
        Tom Yum Prawn Soup|n|3|249|12|fh
        Tom Yum Mushroom Soup|v|3|199|11|
        Papaya Salad|v|3|179|8|p
        Thai Pineapple Fried Rice|v|1|249|13|st
        Mango Sticky Rice|v|0|199|7|"""),
    "Japanese": (("Sakura Bento",), """
        Salmon Sushi|n|0|399|15|fs
        Avocado Cucumber Sushi|v|0|299|13|s
        Prawn Tempura|n|1|389|15|egh
        Vegetable Tempura|v|1|279|14|g
        Chicken Ramen|n|2|349|17|egs
        Miso Vegetable Ramen|v|1|299|16|gs
        Chicken Teriyaki Bowl|n|1|329|15|gs
        Chicken Katsu Curry|n|2|359|18|egs
        Tofu Teriyaki Bowl|v|1|289|14|gs
        Chicken Gyoza|n|1|229|12|gs
        Matcha Ice Cream|v|0|159|3|d|j"""),
    "Korean": (("Seoul Bowl",), """
        Korean Fried Chicken|n|4|319|18|gs
        Chicken Bibimbap|n|3|329|15|es
        Vegetable Bibimbap|v|3|279|14|s
        Tteokbokki|v|4|259|13|gs
        Vegetable Kimbap|v|1|219|12|s
        Chicken Kimbap|n|1|249|12|es
        Kimchi Fried Rice|e|3|259|13|efs
        Japchae Noodles|v|1|249|14|s
        Korean Egg Ramen|e|4|239|11|egs
        Korean Corn Dog|v|1|159|10|dg"""),
    "Continental": (("The Copper Pan",), """
        Grilled Chicken Steak|n|1|369|20|d
        Roast Chicken|n|1|389|25|d
        Chicken Stroganoff|n|1|349|19|d
        Fish Chips|n|0|349|17|fg
        Lemon Butter Grilled Fish|n|1|399|19|df
        Mushroom Risotto|v|0|319|19|d
        Veg Au Gratin|v|0|289|18|dg
        Stuffed Bell Peppers|v|1|269|17|d
        Creamy Mushroom Soup|v|0|169|10|dg
        Caesar Salad|n|0|259|9|defg"""),
    "Kebabs": (("Awadhi Seekh",), """
        Chicken Seekh Kebab|n|3|249|17|
        Mutton Seekh Kebab|n|3|299|18|
        Galouti Kebab|n|2|339|19|dt
        Chicken Malai Tikka|n|1|289|18|dt
        Chicken Reshmi Kebab|n|1|289|18|de
        Fish Tikka|n|3|339|17|df
        Hara Bhara Kebab|v|2|189|14|
        Soya Chaap Tikka|v|3|219|16|dgs
        Chicken Kathi Roll|n|3|159|11|eg
        Paneer Kathi Roll|v|3|149|11|dg
        Egg Roll|e|2|99|9|eg
        Rumali Roti|v|0|39|6|g|j"""),
    "Street Food": (("Chaat Chowk",), """
        Pani Puri|v|3|69|5|g
        Dahi Puri|v|2|89|6|dg
        Sev Puri|v|3|79|6|g
        Bhel Puri|v|2|79|5|gp
        Samosa|v|2|49|6|g
        Dahi Vada|v|1|99|6|d
        Aloo Tikki Chaat|v|3|89|8|d
        Pav Bhaji|v|3|139|11|dg
        Vada Pav|v|3|49|6|gp
        Chole Kulche|v|3|119|9|g
        Bread Pakora|v|2|59|8|g
        Jalebi|v|0|79|6|g|j"""),
    "Healthy": (("Green Bowl Co",), """
        Grilled Chicken Salad|n|1|279|12|
        Chicken Rice Bowl|n|2|289|14|
        Egg White Omelette|e|1|159|9|e
        Quinoa Salad|v|1|259|10|
        Paneer Salad|v|1|239|10|d
        Buddha Bowl|v|1|279|12|st
        Sprouts Salad|v|1|149|7|
        Oats Smoothie Bowl|v|0|199|6|dg
        Fruit Bowl|v|0|149|5||j
        Avocado Toast|v|0|229|8|g
        Clear Vegetable Soup|v|1|129|9|"""),
    "Seafood": (("Fisherman Wharf",), """
        Fish Fry|n|3|279|16|f
        Fish Curry|n|3|299|19|f
        Pomfret Tawa Fry|n|3|429|20|f
        Grilled Salmon|n|1|549|19|f
        Fish Fingers|n|1|249|13|efg
        Prawn Curry|n|3|349|19|h
        Butter Garlic Prawn|n|2|399|17|dh
        Prawn Fried Rice|n|2|289|14|ehs
        Crab Masala|n|4|449|24|h
        Squid Pepper Fry|n|3|329|15|h
        Lemon Rice|v|1|129|9|"""),
    "Desserts": (("Mithai Mandir", "Cake Quarter"), """
        Gulab Jamun|v|0|89|4|dg|j
        Rasmalai|v|0|119|4|dt|j
        Gajar Halwa|v|0|129|6|dt
        Kesar Pista Kulfi|v|0|99|3|dt|j
        Kaju Katli|v|0|199|3|t|j
        Motichoor Ladoo|v|0|99|3|dt|j
        Chocolate Truffle Cake|e|0|179|4|deg
        Red Velvet Cake|e|0|189|4|deg
        Blueberry Cheesecake|e|0|229|4|deg
        Chocolate Brownie|e|0|139|4|deg
        Choco Lava Cake|e|0|149|9|deg
        Belgian Waffle|e|0|189|9|deg
        Vanilla Ice Cream|v|0|89|3|d|j
        Mango Ice Cream|v|0|99|3|d|j"""),
    "Beverages": (("Chai Tapri",), """
        Masala Chai|v|0|39|5|d
        Filter Coffee|v|0|59|5|d|j
        Cappuccino|v|0|139|6|d|j
        Cold Coffee|v|0|149|5|d|j
        Mango Lassi|v|0|99|4|d|j
        Rose Lassi|v|0|89|4|d|j
        Masala Buttermilk|v|1|49|3|d
        Fresh Lime Soda|v|0|69|3||j
        Virgin Mojito|v|0|129|4||j
        Tender Coconut Water|v|0|79|2||j
        Watermelon Juice|v|0|99|4||j
        Orange Juice|v|0|119|4||j
        Strawberry Milkshake|v|0|159|5|d|j
        Cola|v|0|59|2||j"""),
}

# One order is one restaurant, so each place sells something to drink too.
_DRINKS = """
        Cola|v|0|59|2||j
        Fresh Lime Soda|v|0|69|3||j"""
_HOT_DRINKS = dict.fromkeys(("Street Food", "Momos", "Maharashtrian", "Gujarati"), """
        Masala Chai|v|0|39|5|d""") | {
    "South Indian": """
        Filter Coffee|v|0|59|5|d|j""",
    "Desserts": """
        Cappuccino|v|0|139|6|d|j""",
}


@lru_cache
def extra_menu() -> tuple[list[dict], list[dict]]:
    """Rows for the restaurants and dishes tables."""
    dice = random.Random(2026)  # A fixed seed, so every server has the same places and prices.
    restaurants, dishes = [], []
    for city, areas in AREAS.items():
        for cuisine, (names, menu) in _MENUS.items():
            for name in names:
                number = 121 + len(restaurants)
                place = f"X{number}"
                lat, lng = dice.choice(list(areas.values()))
                level = dice.choice((0.9, 1.0, 1.0, 1.15))
                restaurants.append({
                    "id": place, "name": f"{name} {number}", "city": city, "cuisine": cuisine,
                    "description": f"{cuisine} favourites in {city}.",
                    "lat": round(lat + dice.uniform(-0.02, 0.02), 5), "lng": round(lng + dice.uniform(-0.02, 0.02), 5),
                    "rating": round(dice.uniform(3.8, 4.8), 1), "open_hours": "09:00-23:30", "is_open": True,
                    "price_band": 1 + (level > 0.95) + (level > 1.1), "extra": True,
                })
                drinks = "" if cuisine == "Beverages" else _DRINKS + _HOT_DRINKS.get(cuisine, "")
                for line in (menu + drinks).split("\n")[1:]:
                    dish, kind, spice, price, prep, allergens, *jain = line.strip().split("|")
                    dishes.append({
                        "id": f"XD{len(dishes) + 1:04}", "restaurant_id": place, "name": dish, "veg_type": _TYPES[kind],
                        "jain_friendly": bool(jain), "spice_level": int(spice),
                        "allergens": [_ALLERGENS[a] for a in allergens], "price": round(int(price) * level),
                        "prep_minutes": int(prep), "rating": round(dice.uniform(3.7, 4.8), 1),
                    })
    return restaurants, dishes
