/* Kartly catalogue (fixture data; prices in INR) */
window.KARTLY_CATEGORIES = [
  { slug: 'electronics', name: 'Electronics' },
  { slug: 'footwear', name: 'Footwear' },
  { slug: 'clothing', name: 'Clothing' },
  { slug: 'home-kitchen', name: 'Home & Kitchen' },
  { slug: 'bags', name: 'Bags' },
];

(function () {
  const UK = ['UK 6', 'UK 7', 'UK 8', 'UK 9', 'UK 10'];
  const SML = ['S', 'M', 'L', 'XL'];
  const WAIST = ['28', '30', '32', '34', '36'];
  // [slug, name, brand, cat, price, mrp, rating, reviews, sizes, colours, tags, thumb colour]
  const rows = [
    ['boat-airdopes-141', 'boAt Airdopes 141 Wireless Earbuds', 'boAt', 'electronics', 1299, 4490, 4.1, 120344, null, null, 'earbuds wireless bluetooth audio tws', '#334155'],
    ['noise-colorfit-pulse-3', 'Noise ColorFit Pulse 3 Smartwatch', 'Noise', 'electronics', 1799, 4999, 4.0, 45012, null, null, 'watch smartwatch fitness band', '#475569'],
    ['jbl-go-3', 'JBL Go 3 Portable Speaker', 'JBL', 'electronics', 2999, 3999, 4.4, 30877, null, null, 'speaker bluetooth audio portable', '#ea580c'],
    ['sony-wh-ch520', 'Sony WH-CH520 Wireless Headphones', 'Sony', 'electronics', 4490, 5990, 4.3, 18230, null, null, 'headphones headphone wireless audio bluetooth over-ear', '#1e293b'],
    ['mi-power-bank-3i', 'Mi Power Bank 3i 20000mAh', 'Xiaomi', 'electronics', 1999, 2499, 4.2, 98110, null, null, 'powerbank power bank charger battery', '#0f766e'],
    ['logitech-m331', 'Logitech M331 Silent Mouse', 'Logitech', 'electronics', 749, 1295, 4.5, 22054, null, null, 'mouse wireless computer accessories', '#4b5563'],
    ['realme-buds-wireless-3', 'Realme Buds Wireless 3 Neckband', 'Realme', 'electronics', 1499, 2999, 4.0, 15400, null, null, 'earphones neckband wireless audio bluetooth', '#ca8a04'],
    ['sandisk-ultra-128gb', 'SanDisk Ultra 128GB microSD Card', 'SanDisk', 'electronics', 999, 1999, 4.4, 67321, null, null, 'memory card storage microsd sd', '#b91c1c'],

    ['nike-revolution-7', 'Nike Revolution 7 Running Shoes', 'Nike', 'footwear', 3695, 4495, 4.3, 8211, UK, ['Black', 'White', 'Blue'], 'running shoes sports sneakers', '#111827'],
    ['adidas-duramo-sl', 'Adidas Duramo SL Running Shoes', 'Adidas', 'footwear', 3299, 5999, 4.2, 6120, UK, ['Black', 'Grey'], 'running shoes sports', '#374151'],
    ['puma-softride-slides', 'Puma Softride Slides', 'Puma', 'footwear', 1299, 2499, 4.1, 3302, UK, ['Black', 'Navy'], 'slides sandals flip flops', '#1e3a8a'],
    ['bata-oxford', 'Bata Formal Oxford Shoes', 'Bata', 'footwear', 2199, 2799, 3.9, 2140, UK, ['Black', 'Brown'], 'formal shoes leather office', '#78350f'],
    ['campus-north-plus', 'Campus North Plus Sneakers', 'Campus', 'footwear', 1499, 2299, 4.0, 11980, UK, ['White', 'Grey'], 'sneakers casual shoes', '#6b7280'],
    ['skechers-go-walk-6', 'Skechers Go Walk 6 Walking Shoes', 'Skechers', 'footwear', 4999, 6499, 4.5, 4012, UK, ['Black', 'Navy'], 'walking shoes sports', '#1f2937'],
    ['crocs-classic-clog', 'Crocs Classic Clog', 'Crocs', 'footwear', 3995, 4495, 4.4, 9033, UK, ['Black', 'White'], 'clogs sandals', '#15803d'],

    ['levis-511-slim-jeans', "Levi's 511 Slim Fit Jeans", "Levi's", 'clothing', 2599, 3999, 4.2, 12877, WAIST, ['Blue', 'Black'], 'jeans denim pants trousers', '#1d4ed8'],
    ['puma-essentials-tee', 'Puma Essentials Logo T-shirt', 'Puma', 'clothing', 799, 1499, 4.1, 20410, SML, ['Navy', 'White', 'Black'], 'tshirt t-shirt tee shirt', '#1e40af'],
    ['allen-solly-formal-shirt', 'Allen Solly Formal Shirt', 'Allen Solly', 'clothing', 1499, 2199, 4.0, 7605, SML, ['White', 'Light Blue'], 'shirt formal office', '#0369a1'],
    ['hm-relaxed-hoodie', 'H&M Relaxed Fit Hoodie', 'H&M', 'clothing', 1999, 2499, 4.3, 5320, SML, ['Grey', 'Black'], 'hoodie sweatshirt winter', '#52525b'],
    ['uspa-polo', 'U.S. Polo Assn. Polo T-shirt', 'U.S. Polo Assn.', 'clothing', 1199, 1999, 4.1, 9876, SML, ['Navy', 'Red', 'White'], 'polo tshirt t-shirt', '#991b1b'],
    ['jockey-track-pants', 'Jockey Track Pants', 'Jockey', 'clothing', 1099, 1399, 4.4, 30122, SML, ['Black', 'Navy'], 'track pants joggers lowers', '#27272a'],
    ['wrangler-denim-jacket', 'Wrangler Denim Jacket', 'Wrangler', 'clothing', 3499, 4999, 4.2, 1450, SML, ['Blue'], 'jacket denim winter', '#2563eb'],

    ['prestige-electric-kettle', 'Prestige Electric Kettle PKOSS 1.5L', 'Prestige', 'home-kitchen', 1199, 1795, 4.2, 54008, null, null, 'kettle electric kitchen appliance', '#a16207'],
    ['milton-thermosteel-flask', 'Milton Thermosteel Flask 1L', 'Milton', 'home-kitchen', 899, 1270, 4.4, 41220, null, null, 'flask bottle thermos steel', '#57534e'],
    ['pigeon-nonstick-tawa', 'Pigeon Non-stick Tawa 25cm', 'Pigeon', 'home-kitchen', 549, 1100, 4.0, 28411, null, null, 'tawa pan cookware kitchen', '#292524'],
    ['philips-mixer-grinder', 'Philips HL7756 Mixer Grinder 750W', 'Philips', 'home-kitchen', 3999, 5995, 4.3, 37650, null, null, 'mixer grinder kitchen appliance', '#0e7490'],
    ['borosil-lunch-box', 'Borosil Glass Lunch Box Set', 'Borosil', 'home-kitchen', 1150, 1490, 4.3, 8930, null, null, 'lunch box tiffin glass', '#65a30d'],
    ['cello-bottle-set', 'Cello Water Bottle Set of 3', 'Cello', 'home-kitchen', 449, 699, 4.1, 61002, null, null, 'bottle water plastic', '#0284c7'],
    ['solimo-bedsheet', 'Solimo Cotton Double Bedsheet', 'Solimo', 'home-kitchen', 799, 1499, 4.0, 19034, null, null, 'bedsheet bedding cotton', '#9333ea'],
    ['havells-table-lamp', 'Havells LED Table Lamp', 'Havells', 'home-kitchen', 1349, 1999, 4.2, 3077, null, null, 'lamp light study led', '#d97706'],

    ['wildcraft-trailblazer-45l', 'Wildcraft Trailblazer 45L Backpack', 'Wildcraft', 'bags', 2499, 3999, 4.4, 6610, null, null, 'backpack rucksack travel bag trekking', '#166534'],
    ['american-tourister-valex', 'American Tourister Valex Backpack', 'American Tourister', 'bags', 1899, 3200, 4.3, 25080, null, null, 'backpack laptop bag college', '#1e3a8a'],
    ['skybags-brat', 'Skybags Brat Backpack', 'Skybags', 'bags', 1299, 2350, 4.1, 17760, null, null, 'backpack school bag college', '#be123c'],
    ['safari-pentagon-55', 'Safari Pentagon Trolley 55cm', 'Safari', 'bags', 3999, 7400, 4.2, 12090, null, null, 'trolley suitcase luggage travel', '#334155'],
    ['lavie-tote', 'Lavie Tote Bag', 'Lavie', 'bags', 1599, 2999, 4.0, 4433, null, null, 'tote handbag bag women', '#9f1239'],
    ['tommy-leather-wallet', 'Tommy Hilfiger Leather Wallet', 'Tommy Hilfiger', 'bags', 1999, 2799, 4.3, 3301, null, null, 'wallet leather men', '#7c2d12'],
  ];
  window.KARTLY_PRODUCTS = rows.map((r) => ({
    slug: r[0], name: r[1], brand: r[2], cat: r[3], price: r[4], mrp: r[5], rating: r[6], reviews: r[7],
    sizes: r[8], colors: r[9], tags: r[10], thumb: r[11],
  }));
  // "Featured" order of the All products list (12 per page, Load more)
  window.KARTLY_FEATURED = [
    'nike-revolution-7', 'boat-airdopes-141', 'levis-511-slim-jeans', 'prestige-electric-kettle',
    'wildcraft-trailblazer-45l', 'sony-wh-ch520', 'puma-essentials-tee', 'skybags-brat',
    'noise-colorfit-pulse-3', 'adidas-duramo-sl', 'philips-mixer-grinder', 'jbl-go-3',
    'hm-relaxed-hoodie', 'american-tourister-valex', 'crocs-classic-clog', 'mi-power-bank-3i',
    'borosil-lunch-box', 'allen-solly-formal-shirt', 'campus-north-plus', 'realme-buds-wireless-3',
    'lavie-tote', 'uspa-polo', 'skechers-go-walk-6', 'cello-bottle-set',
    'logitech-m331', 'solimo-bedsheet', 'bata-oxford', 'safari-pentagon-55',
    'jockey-track-pants', 'milton-thermosteel-flask', 'puma-softride-slides', 'sandisk-ultra-128gb',
    'havells-table-lamp', 'wrangler-denim-jacket', 'pigeon-nonstick-tawa', 'tommy-leather-wallet',
  ];
  window.KARTLY_STATES = ['Andhra Pradesh', 'Assam', 'Bihar', 'Delhi', 'Goa', 'Gujarat', 'Haryana', 'Karnataka',
    'Kerala', 'Madhya Pradesh', 'Maharashtra', 'Odisha', 'Punjab', 'Rajasthan', 'Tamil Nadu', 'Telangana',
    'Uttar Pradesh', 'Uttarakhand', 'West Bengal'];
})();
