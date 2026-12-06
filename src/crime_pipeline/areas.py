"""Areas of LSOA names: "<area> <3 digits><letter>" (finding P8).

The borough of a crime is its area when that is one of the 33 London boroughs (decision D6).
"Outside London" is used only when the area is known to be outside London: the areas below
are the 279 other areas of the street files 2014-06...2017-05 (all real local authority
names, V8). An area in neither list is unknown: the borough is NULL and K3.21 warns, so a
typo such as "Camdne" is not taken for a place outside London (decision C14).
"""

LONDON_BOROUGHS = frozenset({
    "Barking and Dagenham", "Barnet", "Bexley", "Brent", "Bromley", "Camden", "City of London",
    "Croydon", "Ealing", "Enfield", "Greenwich", "Hackney", "Hammersmith and Fulham", "Haringey",
    "Harrow", "Havering", "Hillingdon", "Hounslow", "Islington", "Kensington and Chelsea",
    "Kingston upon Thames", "Lambeth", "Lewisham", "Merton", "Newham", "Redbridge",
    "Richmond upon Thames", "Southwark", "Sutton", "Tower Hamlets", "Waltham Forest", "Wandsworth",
    "Westminster",
})

OUTSIDE_LONDON_AREAS = frozenset({
    "Adur", "Allerdale", "Arun", "Ashford", "Aylesbury Vale", "Babergh", "Barnsley", "Basildon",
    "Basingstoke and Deane", "Bassetlaw", "Bath and North East Somerset", "Bedford", "Birmingham",
    "Blaby", "Blackburn with Darwen", "Blackpool", "Bolton", "Bournemouth", "Bracknell Forest",
    "Bradford", "Braintree", "Breckland", "Brentwood", "Bridgend", "Brighton and Hove", "Bristol",
    "Broadland", "Bromsgrove", "Broxbourne", "Broxtowe", "Burnley", "Bury", "Calderdale",
    "Cambridge", "Canterbury", "Cardiff", "Carmarthenshire", "Castle Point",
    "Central Bedfordshire", "Ceredigion", "Charnwood", "Chelmsford", "Cheltenham", "Cherwell",
    "Cheshire East", "Cheshire West and Chester", "Chesterfield", "Chichester", "Chiltern",
    "Christchurch", "Colchester", "Copeland", "Corby", "Cornwall", "Cotswold", "County Durham",
    "Coventry", "Crawley", "Dacorum", "Darlington", "Dartford", "Daventry", "Denbighshire",
    "Derby", "Derbyshire Dales", "Doncaster", "Dover", "Dudley", "East Cambridgeshire",
    "East Devon", "East Dorset", "East Hampshire", "East Hertfordshire", "East Lindsey",
    "East Northamptonshire", "East Riding of Yorkshire", "East Staffordshire", "Eastbourne",
    "Eastleigh", "Eden", "Elmbridge", "Epping Forest", "Epsom and Ewell", "Erewash", "Exeter",
    "Fareham", "Fenland", "Flintshire", "Forest Heath", "Forest of Dean", "Fylde", "Gateshead",
    "Gedling", "Gloucester", "Gosport", "Gravesham", "Great Yarmouth", "Guildford", "Gwynedd",
    "Halton", "Harborough", "Harlow", "Harrogate", "Hart", "Hartlepool", "Hastings",
    "Herefordshire", "Hertsmere", "High Peak", "Hinckley and Bosworth", "Horsham",
    "Huntingdonshire", "Hyndburn", "Ipswich", "Isle of Anglesey", "Isle of Wight", "Kettering",
    "King's Lynn and West Norfolk", "Kingston upon Hull", "Kirklees", "Knowsley", "Lancaster",
    "Leeds", "Leicester", "Lewes", "Lichfield", "Lincoln", "Liverpool", "Luton", "Maidstone",
    "Maldon", "Malvern Hills", "Manchester", "Medway", "Melton", "Mendip", "Merthyr Tydfil",
    "Mid Devon", "Mid Suffolk", "Mid Sussex", "Middlesbrough", "Milton Keynes", "Mole Valley",
    "Neath Port Talbot", "New Forest", "Newark and Sherwood", "Newcastle upon Tyne",
    "North Dorset", "North East Derbyshire", "North East Lincolnshire", "North Hertfordshire",
    "North Kesteven", "North Norfolk", "North Tyneside", "North Warwickshire",
    "North West Leicestershire", "Northampton", "Northumberland", "Norwich", "Nottingham",
    "Nuneaton and Bedworth", "Oadby and Wigston", "Oldham", "Oxford", "Pembrokeshire", "Pendle",
    "Peterborough", "Plymouth", "Poole", "Portsmouth", "Powys", "Preston", "Reading", "Redditch",
    "Reigate and Banstead", "Rhondda Cynon Taf", "Richmondshire", "Rochdale", "Rochford", "Rother",
    "Rotherham", "Rugby", "Runnymede", "Rushcliffe", "Rushmoor", "Rutland", "Ryedale", "Salford",
    "Sandwell", "Sedgemoor", "Sefton", "Sevenoaks", "Sheffield", "Shepway", "Shropshire", "Slough",
    "Solihull", "South Bucks", "South Cambridgeshire", "South Derbyshire", "South Gloucestershire",
    "South Hams", "South Holland", "South Kesteven", "South Lakeland", "South Norfolk",
    "South Northamptonshire", "South Oxfordshire", "South Ribble", "South Somerset",
    "South Staffordshire", "South Tyneside", "Southampton", "Southend-on-Sea", "Spelthorne",
    "St Albans", "St Edmundsbury", "St. Helens", "Stafford", "Stevenage", "Stockport",
    "Stockton-on-Tees", "Stoke-on-Trent", "Stratford-on-Avon", "Stroud", "Suffolk Coastal",
    "Sunderland", "Surrey Heath", "Swale", "Swansea", "Swindon", "Tameside", "Tamworth",
    "Tandridge", "Taunton Deane", "Teignbridge", "Telford and Wrekin", "Tendring", "Test Valley",
    "Tewkesbury", "Thanet", "Three Rivers", "Thurrock", "Tonbridge and Malling", "Torbay",
    "Trafford", "Tunbridge Wells", "Uttlesford", "Vale of White Horse", "Wakefield", "Walsall",
    "Warrington", "Watford", "Waveney", "Waverley", "Wealden", "Wellingborough", "Welwyn Hatfield",
    "West Berkshire", "West Lancashire", "West Lindsey", "West Oxfordshire", "West Somerset",
    "Weymouth and Portland", "Wigan", "Wiltshire", "Winchester", "Windsor and Maidenhead",
    "Wirral", "Woking", "Wokingham", "Wolverhampton", "Worcester", "Worthing", "Wrexham",
    "Wychavon", "Wycombe", "Wyre Forest", "York",
})
