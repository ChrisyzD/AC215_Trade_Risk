# Mining weeks

Raw material for designing layer-1 methods: writing rules, mining keywords, training models. These weeks are
never used to estimate recall or to select a method (the tune weeks do that), and a method written from them
lists them in `DERIVED_FROM`. Labelled with the Jev-free design: a random sample of coarse-miss articles
screened blind, every yes fully labelled (the no's are not labelled, so the relevant articles among them are
not counted), plus a random sample of coarse-hit articles. The labelled tables, with every frame field and
the weights, stay local:
`labels/week_<d>/mining_table.parquet` (see [README.md](README.md)). Rebuilt by `layer1-eval mine-summary`.

## Label counts

Region articles: in the week's frame. Phase 1: the region's random sample (coarse-miss: the screened rows).
Stratum rows: phase-1 rows in the stratum. Relevant, weighted: estimated relevant articles in the stratum
across the whole week (sum of final_weight).

| Week | Stratum | Region articles | Phase 1 | Stratum rows | Labelled | Relevant | Borderline | None | Relevant, weighted |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20261005 | coarse-hit | 61,681 | 3,000 | 3,000 | 1,500 | 82 | 150 | 1,268 | 3,372 |
| 20261005 | coarse-miss, screen yes | 333,047 | 60,000 | 3,789 | 3,789 | 94 | 471 | 3,224 | 522 |
| 20261005 | coarse-miss, screen no | 333,047 | 60,000 | 56,211 | 0 | not labelled | | | |
| 20261012 | coarse-hit | 63,790 | 3,000 | 3,000 | 0 | not labelled | | | |
| 20261012 | coarse-miss, screen yes | 332,043 | 25,000 | 1,421 | 1,421 | 27 | 217 | 1,177 | 359 |
| 20261012 | coarse-miss, screen no | 332,043 | 25,000 | 23,579 | 0 | not labelled | | | |

## Relevant titles in coarse-miss (121)

Every coarse-miss title labelled relevant, with the label's category and one-sentence reason.

| Week | Screen | Category | Title | Source | Reason |
|---|---|---|---|---|---|
| 20261005 | yes | disruption | 'Unacceptable': India reacts after Russian strike injures Indian sailor on Black Sea ship \| India News | indiatimes.com | Russian strike on a ship in the Black Sea is an attack on shipping. |
| 20261005 | yes | disruption | 'We condemn attacks that endanger the lives of our seafarers': MEA on Black Sea attack | newindianexpress.com | Attack on shipping in the Black Sea endangering seafarers. |
| 20261005 | yes | disruption | 2 killed after Isaias crashes into US Gulf Coast | actionnewsjax.com | A hurricane landfall on the US Gulf Coast plausibly disrupts ports, refineries and shipping. |
| 20261005 | yes | disruption | 7.7-magnitude quake rocks Panama, triggers tsunami warning | hindustantimes.com | A major quake in Panama could plausibly disrupt Panama Canal transits and port operations. |
| 20261005 | yes | disruption | A 'self-inflicted problem': Salmon industry loses key feed ingredient | intrafish.com | Salmon farming loses a key feed input, a shortage of a traded input. |
| 20261005 | yes | disruption | Almost no locomotives left: How Russia's strikes are choking Ukraine's lifeline | wn.com | Strikes destroying Ukraine's locomotives choke rail freight, including export flows. |
| 20261005 | yes | disruption | Attack on Riyadh int'l airport causes injuries, suspends operations: Saudi aviation authority-Xinhua | english.news.cn | Attack suspends operations at an international airport, disrupting air cargo and transport. |
| 20261005 | yes | disruption | Bulgaria ends search for missing crew from drone-hit ship \| The Peninsula Qatar | thepeninsulaqatar.com | Drone attack on a merchant ship is an attack on shipping. |
| 20261005 | yes | disruption | Bulgaria's Danube Section Reaches Critically Low Levels - Novinite.com | novinite.com | Critically low Danube levels restrict barge freight on a major inland shipping route. |
| 20261005 | yes | disruption | Bulgaria: "Two ships hit by drones on the Black Sea coast". One sank, the crew missing | odnako.org | Drone attack on two ships in the Black Sea, one sunk. |
| 20261005 | yes | disruption | Bulgarian PM after meeting with Budanov: Indications one warring party involved in UAV attacks on ships near Bulgaria, but no evidence yet | interfax.com.ua | Drone attacks on ships in the Black Sea near Bulgaria. |
| 20261005 | yes | disruption | Chrysler's Last Car Standing Faces Major Production Headaches After Union Deadlock | carbuzz.com | Union deadlock disrupting car production, a labour disruption to vehicle output. |
| 20261005 | yes | disruption | Collective bargaining agreement reached at Sibanye-Stillwater, strike over | kpax.com | End of a strike at a major platinum-group and gold miner affects metal supply. |
| 20261005 | yes | disruption | Deficient rains take toll on paddy plantation, acreage dips 15.6 lakh hectares | tribuneindia.com | Deficient rains cutting paddy acreage hits production of rice, a major traded commodity. |
| 20261005 | yes | disruption | Diageo Cameronbridge strike to escalate over job cut threat | foodmanufacture.co.uk | Escalating strike at a major Scotch distillery could disrupt exported spirits production. |
| 20261005 | yes | disruption | Drone Attacks Hit Two Ships in Black Sea, One Crew Member Missing | en.tempo.co | Drone attacks on ships in the Black Sea are attacks on shipping. |
| 20261005 | yes | disruption | EU countries agreed oil stock releases be done under IEA's decision, EU spokesperson says | middleeasteye.net | Coordinated emergency oil stock releases respond to a supply shortfall and change oil availability. |
| 20261005 | yes | disruption | Embassy Says Injured Indian Crew Members on MT On Peace Are Recovering | idrw.org | Injured crew of tanker MT On Peace point to an attack on shipping. |
| 20261005 | yes | disruption | Evening news wrap: MEA condemns attacks on seafarers, IAF gets new chief, opposition steps up protest against CEC and more | indiatimes.com | Attacks on seafarers indicate attacks on shipping. |
| 20261005 | yes | disruption | FMD pressure spreads across livestock value chain - Republikein - Jou Land, Jou Taal, Jou Nuus | republikein.com.na | Foot-and-mouth disease spread hits livestock supply and exports. |
| 20261005 | yes | disruption | FMD spreads to 17 \|\|Kharas farms | namibian.com.na | Foot-and-mouth spread in Namibia's Kharas region threatens livestock and beef exports. |
| 20261005 | yes | disruption | From a pineapple surplus to a seasonal supply shortfall | freshplaza.com | Supply shortfall of a traded fruit commodity. |
| 20261005 | yes | disruption | Further reduction in OSB supply in North America | euwid-wood-products.com | Further cut in North American OSB supply affects a cross-border traded wood product. |
| 20261005 | yes | disruption | IEA to meet Wednesday over proposed release of reserves, say two EU diplomats | whbl.com | IEA weighing an emergency oil stock release, a response to an oil supply shock. |
| 20261005 | yes | disruption | India Condemns Attack On Ship MV Royad Mammadov In Black Sea That Killed 2 Seafarers | freepressjournal.in | Named attack on a merchant ship in the Black Sea disrupts shipping. |
| 20261005 | yes | disruption | India condemns attack on MT On Peace, 11 indian crew members injured | asianews.network | Attack on a tanker is an attack on shipping. |
| 20261005 | yes | disruption | India navigating multipolar 'age of flux', says Jaishankar; talks on with Russia, Ukraine for safe Black Sea passage | indiatimes.com | Talks on safe Black Sea passage concern a key shipping lane for traded goods. |
| 20261005 | yes | disruption | Indian power plants' depleted coal reserves raise blackout risk | moneycontrol.com | Coal shortage at Indian power plants is a shortage of a traded commodity that could raise imports. |
| 20261005 | yes | disruption | Ineos mothballs Hull chemical plants threatening thousands of jobs across UK's Humber region | wsws.org | Major chemical producer halting output at UK plants. |
| 20261005 | yes | disruption | Iran War has costly effects on local cotton, cattle farmers | moultonadvertiser.com | A named war raising input costs for cotton and cattle farmers is a supply-event effect on traded goods. |
| 20261005 | yes | disruption | Iran seeks more electricity from Türkiye, Turkmenistan as war hits industry | news.az | War damage to Iranian industry drives cross-border electricity imports, a supply shortage event. |
| 20261005 | yes | disruption | KSA: Several wounded in Riyadh airport attack, operations suspended, Saudi aviation authority says | gdnonline.com | Attack suspends operations at Riyadh airport, disrupting transport including air cargo. |
| 20261005 | yes | disruption | Kusum pharma assesses destroyed Ukrainian Sumy plant, shifts supply to India | interfax.com.ua | Destroyed pharma plant forces supply shift, affecting traded medicine production. |
| 20261005 | yes | disruption | Louisiana-Pacific shutting down Maniwaki for two months | euwid-wood-products.com | Major wood-products producer halting output at a Quebec mill for two months. |
| 20261005 | yes | disruption | Major blaze at Karachi garment factory contained after four-hour firefighting | geo.tv | Fire at an export garment factory hits production of traded goods. |
| 20261005 | yes | disruption | Mexico Absorbs 20% Cut in US Gas Supply | riotimesonline.com | A 20% cut in US gas exports to Mexico affects traded energy supply. |
| 20261005 | yes | disruption | Micron Taiwan union authorizes strike over bonus dispute (MU:NASDAQ) | seekingalpha.com | Strike authorization at a Taiwan memory-chip maker threatens semiconductor output. |
| 20261005 | yes | disruption | Micron Workers in Taiwan Authorize Strike as AI Memory Squeeze Deepens | theepochtimes.com | Strike authorization at Micron's Taiwan memory plants amid a memory chip shortage threatens supply of traded semiconductors. |
| 20261005 | yes | disruption | Micron's Taoyuan union in Taiwan secures authorisation to strike | asiaone.com | Strike authorisation at Micron's Taiwan memory fab threatens chip production. |
| 20261005 | yes | disruption | Middle East oil flows reach 80% of pre-war levels, Shell CEO Sawan says (SHEL:NYSE) | seekingalpha.com | Middle East oil export flows still below pre-war levels after war disruption. |
| 20261005 | yes | disruption | Moldova suspends Palanca-Mayaki-Udobne checkpoint after Russian shell impact, border guard wounded | interfax.com.ua | Shelling closes a Moldova-Ukraine border crossing used for freight. |
| 20261005 | yes | disruption | No Drone Debris Found on Damaged Black Sea Ship, Bulgarian Officials Say - Novinite.com | novinite.com | Damaged ship in the Black Sea, likely a shipping attack incident. |
| 20261005 | yes | disruption | PM Radev calls emergency meeting after drone attacks on two ships in Bulgarian EEZ, with one sunk | sofiaglobe.com | Drone attacks on ships in Black Sea waters, one sunk. |
| 20261005 | yes | disruption | Protecting seafarers critical India urges de-escalation following Black Sea ship attacks | orissapost.com | Ship attacks in the Black Sea disrupt shipping. |
| 20261005 | yes | disruption | RIGHT SPEAK: 163 C-Clashes in F-Line: 22 in Kostiantynivka Dir, 21 in Pokrovsk Dir, 6 in Lyman Dir; RU Damages Kyiv's Northern Bridge; UKR's Strikes Have Wrecked Over half of RU's Oil Ref Capacity; Plague Death Triggers Quarantine,Mask Mandates in RU's Irkutsk Reg; UKR HITS: Fighter Jets, Ammo Depot at Airfield in RU's  Adygea Repub; Plant Prod Components for Kh-101 and Iskander-M; RU Buk-M3 and Drone Launch Sites, LIVE UPDATES, DETAILS, and LOTS MORE | rightspeak.net | Ukrainian strikes wrecking over half of Russia's oil refining capacity hit traded fuel supply. |
| 20261005 | yes | disruption | Riyadh Airport Attacked again: Death Toll Rises, Injuries Reported, UAE Flights Disrupted | gulfnews.com | Repeated attack on Riyadh airport disrupting regional flights, a transport hub disruption. |
| 20261005 | yes | disruption | Romania: Ship hit by drone near a Romanian platform in the Black Sea | romaniapress.com | Drone attack on a ship in the Black Sea is an attack on shipping. |
| 20261005 | yes | disruption | Sailor from ship hit in Bulgaria's Black Sea EEZ blames Russia – The Sofia Globe | sofiaglobe.com | A merchant ship was hit in the Black Sea, an attack on shipping. |
| 20261005 | yes | disruption | SalMar harvests affected by ISA | intrafish.com | Fish disease hits harvests of a major salmon exporter. |
| 20261005 | yes | disruption | Samsung reportedly turns to Winbond for TV DRAM as legacy memory supply tightens | digitimes.com | Tightening legacy DRAM supply forces Samsung to switch suppliers, a shortage of a traded input. |
| 20261005 | yes | disruption | Saudi Airports Hit by Missile and Drone Attacks as Aviation Risk Grows | rustourismnews.com | Missile and drone attacks on Saudi airports disrupt air transport and cargo. |
| 20261005 | yes | disruption | Somalia: All 7 Surviving Pakistani Crew Members Rescued After Somalia Pirate Hijacking | allafrica.com | Pirate hijacking of a vessel off Somalia is an attack on shipping. |
| 20261005 | yes | disruption | Terrible Russian Geran strike destroys major pharmaceutical plant in Kyiv - Threat of extinction for critical antibiotics | bankingnews.gr | Strike destroys a major pharmaceutical plant, threatening antibiotic supply. |
| 20261005 | yes | disruption | Three killed as seven Pakistani sailors survive Somalia hijacking | news.az | Deadly hijacking of a vessel off Somalia is an attack on shipping. |
| 20261005 | yes | disruption | Trump says Russia and Ukraine have agreed to stop bombing oil plants | metro.co.uk | Halt to strikes on oil plants changes Russian and Ukrainian fuel production and export supply. |
| 20261005 | yes | disruption | U.S.-Israeli strikes on Iran's energy facilities create | bignewsnetwork.com | Strikes on Iranian energy facilities hit energy production; headline is truncated. |
| 20261005 | yes | disruption | UAE overtakes US as India's top LPG supplier in September as Gulf shipments rebound | moneycontrol.com | Shift in India's LPG supply as Gulf shipments rebound after a disruption. |
| 20261005 | yes | disruption | US Embassy in Jordan Warns Americans Across Region of Rising Risks After Yemeni Attacks on Saudi Infrastructure | islamicinvitationturkey.com | Named Yemeni attacks on Saudi infrastructure could hit oil production and Gulf shipping. |
| 20261005 | yes | disruption | US-Israeli strikes on Iran's energy facilities create 'serious' environmental hazards: FM | ianslive.in | Strikes on Iran's energy facilities hit oil and gas production. |
| 20261005 | yes | disruption | Ukraine Hits Military Targets Deep Inside Russia – Airfield, Drone Hubs, Oil Sites | kyivpost.com | Strikes on Russian oil sites can cut fuel output and exports. |
| 20261005 | yes | disruption | Ukraine Targets Major Russian Oil Hub During Massive Drone Attack on Moscow Region | kyivpost.com | Drone attack on a major Russian oil hub can disrupt fuel supply and exports. |
| 20261005 | yes | disruption | Unifor to hold strike authorization votes as Stellantis talks remain stalled | am800cklw.com | Strike votes at Stellantis Canada threaten auto production traded across the border. |
| 20261005 | yes | disruption | Workers take industrial action at Kingston Freeport Terminal | jamaicaobserver.com | Industrial action at a container port terminal disrupts cargo flow. |
| 20261005 | yes | policy | 'First Time in History': Bessent Says Iran Faces Zero Oil Revenue This Week — Tehran Warns of Economic Crisis | breitbart.com | US pressure cutting Iran's oil revenue to zero implies a sanctions or blockade halt to Iranian oil exports. |
| 20261005 | yes | policy | Bird flu returns: GB loses disease-free status | shootinguk.co.uk | Loss of bird-flu-free status triggers restrictions on British poultry exports. |
| 20261005 | yes | policy | California man charged in scheme to route over $300 million in restricted AI servers | alipac.us | Criminal case enforcing export controls on restricted AI servers. |
| 20261005 | yes | policy | California to Ban Manufactured Quartz Due to Silicosis Cases \| | sfexaminer.com | Government ban on a largely imported product changes its legality for traders. |
| 20261005 | yes | policy | Candace Owens on Trump importing Argentinian beef: "We're waking up too fast, and they got to just get parasites in our stomach as fast as possible" | mediamatters.org | Reaction to the US move to import more Argentine beef. |
| 20261005 | yes | policy | Chinese Auto Show Argentina: Brands Surge as Milei Opens Market | shafaqna.com | Argentina's market opening to imports is driving Chinese car brand entry. |
| 20261005 | yes | policy | Consumer Reports: FCC bans some robovacs, routers and drones | wisn.com | FCC ban on certain foreign robovacs, routers and drones restricts imports of those devices. |
| 20261005 | yes | policy | Critical Raw Materials: 46 New Strategic Projects Selected | bruxelles2.eu | EU Critical Raw Materials strategic projects are a concrete supply-security measure for traded minerals. |
| 20261005 | yes | policy | Daily recap: EU CATCH system 'risks leaving Europe without seafood'; Weak supply squeezes US market for single-frozen Alaska pollock | undercurrentnews.com | EU CATCH import catch-certificate system threatens seafood imports into Europe. |
| 20261005 | yes | policy | EU Selects 46 Projects to Boost Critical Raw Materials Supply | miragenews.com | EU strategic project selection under its critical raw materials policy is a supply-security measure for traded minerals. |
| 20261005 | yes | policy | EU plans centralised energy purchases as prices rise | tradearabia.com | EU joint energy purchasing is a concrete measure on imported energy. |
| 20261005 | yes | policy | EU to delay methane emissions rules for one year and no more, energy chief says | hot96.com | Delay of EU methane rules affects requirements on imported oil and gas. |
| 20261005 | yes | policy | EU's new list of critical mineral projects focuses on clean energy metals – POLITICO | politico.eu | EU critical raw materials strategic project list is a trade-related supply-security subsidy measure. |
| 20261005 | yes | policy | EU-China talks enter critical phase as trade chief Šefčovič touches down in Beijing | euronews.com | EU trade chief in Beijing for critical-phase EU-China trade talks. |
| 20261005 | yes | policy | Indonesia's Mandatory Halal Certification Deadline Set for October 18 | en.tempo.co | Mandatory halal certification deadline applies to imported goods in Indonesia. |
| 20261005 | yes | policy | Lee Orders Agencies Not to Apply for Membership in Pacific Rim Trade Bloc in 2026 | kbs.co.kr | South Korea decides not to apply to the CPTPP trade bloc this year, a trade-deal development. |
| 20261005 | yes | policy | Netherlands searches Israeli travelers for Judea and Samaria products | jns.org | Dutch enforcement of a restriction on settlement-made goods is an import measure. |
| 20261005 | yes | policy | New REACH Restrictions Prohibit Certain PFHxA Concentrations | natlawreview.com | EU REACH restriction on PFHxA limits chemicals in products placed on the EU market, including imports. |
| 20261005 | yes | policy | Poland pushes EU toward complete cutoff of Russian energy amid security threats | thenews.com.pk | Push for an EU ban on Russian energy imports is a trade measure in negotiation. |
| 20261005 | yes | policy | Purchasing from overseas under new rules for High-Value Goods Levy | geekzone.co.nz | New levy rules on high-value goods bought from overseas, an import tax measure. |
| 20261005 | yes | policy | Qualcomm licenses Huawei's LogicFolding patents as US curbs reshape chip ties | digitimes.com | Effect of US chip export curbs on US-China semiconductor ties. |
| 20261005 | yes | policy | Russia warns: Armenia will not be sold gas at a preferential price | aysor.am | Russia ending preferential gas pricing for Armenia changes cross-border gas costs. |
| 20261005 | yes | policy | Saraki hails FG's directive on local vehicle purchases, recalls 2016 Senate bill | pmnewsnigeria.com | Nigerian government directive to buy locally made vehicles is a local-content rule affecting vehicle imports. |
| 20261005 | yes | policy | Swedish opposition could force shift on EU-Israel Association Agreement | wn.com | Possible change in Sweden's stance on the EU-Israel Association Agreement, a trade agreement under review. |
| 20261005 | yes | policy | The FCC has decertified two more Chinese test labs. | theverge.com | US regulator decertifying Chinese test labs restricts certification of imported electronics. |
| 20261005 | yes | policy | Toilet seats, toys and hair clips: The strangest items Israel still barred from Gaza | middleeasteye.net | Israeli restrictions barring specific goods from entering Gaza are an import restriction on named products. |
| 20261005 | yes | policy | Trump Tells South Korea to Join Alaska Deal or Pay More | politicalwire.com | US pressures South Korea to join the Alaska LNG deal or face higher costs, likely tariffs. |
| 20261005 | yes | policy | US DHS gains access to Pamir forced labour intelligence tool | just-style.com | DHS forced-labour intelligence tool supports enforcement of import bans on forced-labour goods. |
| 20261005 | yes | policy | US FCC to vote to ban Chinese labs from testing US electronics | 933thedrive.com | FCC ban on Chinese test labs affects certification of electronics entering the US market. |
| 20261005 | yes | policy | US Funds 6K Additive With $50 Million to End Chinese Tungsten Dependence Before 2027 Ban | techtimes.com | US subsidy to replace Chinese tungsten ahead of a named 2027 ban. |
| 20261005 | yes | policy | ਅਟਾਰੀ ਬਾਰਡਰ ਖੁੱਲ੍ਹਣ ਨਾਲ ਹੀ ਪੰਜਾਬ ਬਣ ਸਕਦਾ ਹੈ ਵਪਾਰਕ ਹੱਬ : ਮਰਵਾਹਾ - Punjab can become a trade hub only if the Attari border opens: Marwaha | punjabijagran.com | Call to reopen the closed Attari border trade route reacts to an existing trade closure. |
| 20261012 | yes | disruption | Black Sea drone attack on two ships condemned as 'unacceptable' escalation of Russian war | aol.com | Drone attack on ships in the Black Sea is an attack on shipping. |
| 20261012 | yes | disruption | Bulgaria to Deploy More Unmanned Systems After Black Sea Ship Attacks - Novinite.com | novinite.com | Response to attacks on ships in the Black Sea, a shipping-lane disruption. |
| 20261012 | yes | disruption | Bus and train collide on French side of Channel Tunnel leaving 19 injured | lbc.co.uk | Collision in the Channel Tunnel can disrupt a major cross-border freight route. |
| 20261012 | yes | disruption | Caucasian Knot \| An Azerbaijani sailor was injured in the attack on the ship in the Black Sea. | eng.kavkaz-uzel.eu | Attack on a ship in the Black Sea is an attack on shipping. |
| 20261012 | yes | disruption | Channel Tunnel crash horror as train and bus collide - 19 casualties | manchestereveningnews.co.uk | Crash in the Channel Tunnel, a key UK-EU freight route, likely disrupts transport. |
| 20261012 | yes | disruption | Fewer festive bargains for smartphone buyers as memory chip costs soar | livemint.com | Soaring memory chip costs reflect a shortage of a traded electronics input raising smartphone prices. |
| 20261012 | yes | disruption | IEA Speeds Emergency Oil Release | oilprice.com | Coordinated emergency oil stock release responding to a supply shortfall changes oil availability. |
| 20261012 | yes | disruption | KSA Business: Riyadh airport ops suspended till Oct 17, air travel hit | gdnonline.com | Suspension of Riyadh airport operations closes a major transport hub including air cargo. |
| 20261012 | yes | disruption | KSA: Saudi energy minister says kingdom must make 'serious' response to attacks | gdnonline.com | Saudi energy minister responding to attacks, implying attacks on oil infrastructure. |
| 20261012 | yes | disruption | Lengthy train strike finally over \| Norway's News in English — www.newsinenglish.no | newsinenglish.no | End of a lengthy rail strike in Norway, a named transport disruption. |
| 20261012 | yes | disruption | Luksic Mining Company Claims Legal Compliance Amid Illegal Replacement Allegations from Unions During Strike | elciudadano.com | Strike at a Luksic group copper mine in Chile can hit output of a traded metal. |
| 20261012 | yes | disruption | Mideast Stocks: Gulf markets mixed; Saudi stocks hardest hit on Aramco attack | zawya.com | Market move tied to a named attack on Aramco, an oil supply event. |
| 20261012 | yes | disruption | Nineteen hurt after train and bus crash at the Channel Tunnel entrance | dailymail.com | Crash at the Channel Tunnel entrance likely disrupts a key cross-border freight route. |
| 20261012 | yes | disruption | Oil falls after Trump declares 'energy ceasefire' between Russia and Ukraine | cnbcafrica.com | Oil price move explained by a named energy-infrastructure ceasefire affecting supply risk. |
| 20261012 | yes | disruption | Overnight Russian attack on railway spans 5 regions, no casualties, workers restoring service – board chairman | interfax.com.ua | Attack on Ukrainian railways across regions disrupts freight transport. |
| 20261012 | yes | disruption | Saudi Arabia extends suspension of King Khalid International Airport operations in Riyadh | thepeninsulaqatar.com | Extended closure of Riyadh's main airport disrupts air cargo. |
| 20261012 | yes | disruption | U.S. steel prices surge to four-year highs as overseas supplies decline sharply (NUE:NYSE) | seekingalpha.com | Sharp US steel price rise explained by a sharp decline in overseas supply. |
| 20261012 | yes | disruption | US wholesale: Mahi prices find floor as catch remains weak, buyers scoop up alternatives | undercurrentnews.com | Weak mahi catch limits supply of an imported seafood and moves prices. |
| 20261012 | yes | policy | Colombia Resumes Ecuador Power Sales 16 Oct | riotimesonline.com | Colombia resuming cross-border electricity sales to Ecuador is a change in a cross-border export suspension. |
| 20261012 | yes | policy | Gazan merchants being taxed, threatened as private sector goods delivery halted, Israel says | clevelandjewishnews.com | A halt to private-sector goods deliveries into Gaza is a restriction on the cross-border flow of goods. |
| 20261012 | yes | policy | Law of the Sea comes to life in the hunt for sanctioned Russian oil  - Dominican Republic Post – Caribbean News, Business, Travel & Culture | dominicanrepublicpost.com | Enforcement of sanctions on Russian oil shipments is a trade-related sanctions development. |
| 20261012 | yes | policy | New EU PFHxA Limits Take Effect Amid Expanding PFAS Rules For Apparel And Textiles | mondaq.com | EU PFHxA limits restrict apparel and textiles placed on the EU market, including imports. |
| 20261012 | yes | policy | Oman tightens rules on ozone-depleting substances | omanobserver.om | Tighter rules on ozone-depleting substances typically restrict their import and trade. |
| 20261012 | yes | policy | Orange Spain seeking Huawei reimbursement if Chinese equipment banned - report | telecompaper.com | Possible Spanish ban on Chinese Huawei telecom equipment is a restriction on imported goods. |
| 20261012 | yes | policy | Pineapples likely to be exported to US next year: ministry | taipeitimes.com | Ministry signals new market access for pineapple exports to the US. |
| 20261012 | yes | policy | Taiwanese pineapples to be exported to US next year | taipeitimes.com | New market access for Taiwanese pineapples into the US implies an import approval. |
| 20261012 | yes | policy | The Armenian-Turkish border could open before new special envoys are appointed. Mirzoyan | tert.am | Possible opening of the closed Armenia-Turkey border would open a trade route. |
