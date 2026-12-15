"""Items each supplier category sells: (description, unit, min price, max price, min qty, max qty).

Prices are AED excluding VAT, realistic for a UAE restaurant group but fictional.
"""

ITEMS = {
    "produce": [("Tomatoes", "kg", 4.5, 8.5, 10, 60), ("Onions red", "kg", 2.5, 4.5, 10, 50),
                ("Cucumber", "kg", 4.0, 7.0, 5, 30), ("Lettuce iceberg", "pc", 3.0, 6.0, 10, 40),
                ("Bell pepper mix", "kg", 9.0, 15.0, 5, 20), ("Potatoes", "kg", 2.0, 3.8, 20, 80),
                ("Parsley bunch", "bunch", 1.0, 2.5, 20, 60), ("Lemons", "kg", 5.0, 9.0, 5, 25)],
    "meat": [("Lamb leg bone-in", "kg", 38.0, 52.0, 10, 40), ("Beef tenderloin", "kg", 85.0, 120.0, 5, 20),
             ("Minced beef", "kg", 32.0, 42.0, 10, 40), ("Lamb chops", "kg", 60.0, 78.0, 5, 20)],
    "seafood": [("Hammour fillet", "kg", 70.0, 95.0, 5, 20), ("Shrimps 21/25", "kg", 55.0, 75.0, 5, 25),
                ("Salmon fillet", "kg", 80.0, 110.0, 5, 15), ("Calamari rings", "kg", 30.0, 45.0, 5, 20)],
    "dairy": [("Full cream milk 2L", "btl", 9.5, 12.0, 20, 80), ("Labneh 1kg", "tub", 14.0, 19.0, 5, 30),
              ("Mozzarella block", "kg", 32.0, 44.0, 5, 20), ("Butter unsalted 500g", "pc", 16.0, 22.0, 10, 40),
              ("Greek yoghurt 1kg", "tub", 12.0, 17.0, 5, 30)],
    "bakery": [("Croissant butter", "pc", 2.2, 3.5, 40, 150), ("Sourdough loaf", "pc", 12.0, 18.0, 10, 40),
               ("Burger buns", "pack", 9.0, 14.0, 10, 40), ("Baguette", "pc", 4.0, 6.5, 20, 80)],
    "beverages": [("Still water 500ml x24", "case", 14.0, 20.0, 10, 50), ("Sparkling water 330ml x24", "case", 38.0, 55.0, 5, 20),
                  ("Water 5 gallon", "btl", 8.0, 12.0, 10, 40)],
    "dry_goods": [("Basmati rice 25kg", "bag", 140.0, 190.0, 2, 10), ("Flour 50kg", "bag", 95.0, 130.0, 2, 8),
                  ("Sugar 50kg", "bag", 120.0, 160.0, 1, 5), ("Pasta penne 5kg", "pack", 28.0, 40.0, 4, 20),
                  ("Chickpeas 25kg", "bag", 150.0, 210.0, 1, 4)],
    "cleaning": [("Floor cleaner 5L", "can", 22.0, 35.0, 4, 20), ("Dish detergent 20L", "can", 85.0, 120.0, 1, 6),
                 ("Sanitiser 5L", "can", 40.0, 60.0, 2, 10), ("Paper towel rolls", "case", 45.0, 70.0, 2, 10)],
    "gas": [("LPG cylinder 44kg refill", "cyl", 230.0, 290.0, 2, 8), ("Cylinder deposit", "cyl", 150.0, 150.0, 0, 1)],
    "laundry": [("Table linen wash", "pc", 2.5, 4.0, 100, 400), ("Chef uniform wash", "pc", 6.0, 9.0, 20, 80),
                ("Napkins wash", "pc", 0.6, 1.2, 200, 800)],
    "packaging": [("Takeaway box large", "case", 65.0, 95.0, 2, 10), ("Paper bags kraft", "case", 48.0, 70.0, 2, 8),
                  ("Cling film 45cm", "roll", 18.0, 28.0, 4, 20)],
    "maintenance": [("Cold room servicing", "job", 1800.0, 3200.0, 1, 1), ("Exhaust hood deep clean", "job", 1500.0, 2600.0, 1, 1),
                    ("Compressor replacement parts", "set", 900.0, 1600.0, 1, 1)],
    "pest_control": [("Monthly pest control service", "visit", 350.0, 550.0, 1, 1), ("Rodent bait stations", "pc", 25.0, 40.0, 4, 12)],
    "coffee": [("Espresso blend beans 1kg", "kg", 75.0, 105.0, 5, 25), ("Decaf beans 1kg", "kg", 85.0, 115.0, 1, 5)],
    "ice": [("Ice cubes 10kg bag", "bag", 8.0, 12.0, 20, 80), ("Crushed ice 10kg", "bag", 9.0, 13.0, 10, 40)],
    "spices": [("Cumin ground 1kg", "kg", 28.0, 40.0, 1, 6), ("Sumac 1kg", "kg", 32.0, 48.0, 1, 4),
               ("Saffron 10g", "pack", 45.0, 65.0, 1, 5), ("Black pepper 1kg", "kg", 38.0, 55.0, 1, 5)],
    "frozen": [("French fries 2.5kg", "bag", 18.0, 26.0, 10, 40), ("Frozen peas 2.5kg", "bag", 16.0, 23.0, 4, 15),
               ("Frozen chicken breast", "kg", 22.0, 30.0, 10, 40)],
    "uniforms": [("Chef jacket embroidered", "pc", 95.0, 140.0, 10, 30), ("Waiter apron", "pc", 35.0, 55.0, 10, 40)],
    "waste": [("Waste collection monthly", "month", 900.0, 1400.0, 1, 1), ("Used oil collection", "drum", 0.0, 0.0, 0, 0)],
    "general": [("Kitchen utensils set", "set", 120.0, 220.0, 1, 5), ("Gloves nitrile box", "box", 18.0, 28.0, 10, 40),
                ("Hairnets pack", "pack", 12.0, 18.0, 5, 20)],
    "poultry": [("Whole chicken 1.1kg", "pc", 13.0, 17.0, 30, 120), ("Chicken thighs boneless", "kg", 19.0, 26.0, 10, 40),
                ("Eggs tray 30", "tray", 14.0, 19.0, 10, 40)],
    "fruit": [("Oranges for juice", "kg", 4.0, 7.0, 20, 80), ("Watermelon", "kg", 2.0, 3.5, 20, 60),
              ("Mango fresh", "kg", 9.0, 16.0, 5, 25), ("Fresh orange juice 1L", "btl", 9.0, 13.0, 10, 40)],
    "disposables": [("Paper napkins", "case", 55.0, 80.0, 2, 10), ("Straws paper", "case", 40.0, 60.0, 1, 5),
                    ("Wooden cutlery set", "case", 70.0, 100.0, 1, 5)],
    "oils": [("Extra virgin olive oil 5L", "can", 85.0, 125.0, 2, 10), ("Sunflower oil 18L", "can", 95.0, 130.0, 2, 8)],
    "bread": [("Arabic bread large", "pack", 4.0, 6.0, 30, 120), ("Samoon bread", "pack", 5.0, 7.5, 20, 60)],
}

# Deliveries per outlet in the 12 December days we generate, by category.
DELIVERIES_DEC = {
    "produce": 4, "bread": 4, "bakery": 2, "poultry": 2, "dairy": 2, "meat": 2, "seafood": 1, "fruit": 1,
    "ice": 1, "beverages": 1, "dry_goods": 1, "frozen": 1, "cleaning": 1, "gas": 1, "laundry": 1,
    "packaging": 1, "coffee": 1, "oils": 1, "spices": 1, "disposables": 1, "general": 1,
    "pest_control": 1, "waste": 1, "uniforms": 1, "maintenance": 1,
}

PETTY_CASH_ITEMS = [
    ("Lemons and mint", 12.0, 45.0), ("Ice bags", 15.0, 60.0), ("Bread rolls urgent", 10.0, 40.0),
    ("Light bulbs", 18.0, 65.0), ("Plumbing repair", 80.0, 350.0), ("Taxi to supplier", 20.0, 70.0),
    ("Printer paper and pens", 15.0, 55.0), ("Cleaning cloths", 10.0, 35.0), ("Batteries", 12.0, 48.0),
    ("Fresh herbs", 8.0, 30.0), ("Gas lighter and matches", 5.0, 20.0), ("Tape and markers", 9.0, 30.0),
]

SALES_ITEMS = ["Food", "Beverages", "Desserts", "Delivery platform orders"]
