import { supabase } from './supabase';

export type SupplyItem = {
  id?: string; cat: string; name: string; brand: string; price: number; unit: string;
  img: string; badge?: string | null; desc: string; stock?: number | null; supplier?: string | null; sid?: string;
};

// Mirrors SUPPLY_ITEMS in static/index.html (offline / empty-table fallback).
const S = (cat: string, name: string, brand: string, price: number, unit: string, img: string, badge: string, desc: string): SupplyItem => ({ cat, name, brand, price, unit, img, badge, desc });
export const SUPPLY_FALLBACK: SupplyItem[] = [
  S('seeds', 'Longe 5H Maize Seed', 'NASECO', 45000, '2kg bag', '1560493676-696fc1c5d2bf', 'Best Seller', 'High-yielding NARO-released hybrid. 8–9t/ha potential. MLN tolerant.'),
  S('seeds', 'Tomato Seedlings (F1 Hybrid)', 'AgroWays UG', 12000, 'tray/50', '1546094096-0df4bcaaa337', 'Organic', 'Roma F1 hybrid. Disease resistant. Ready for transplanting at 3–4 weeks.'),
  S('seeds', 'NAROCAS 1 Cassava Cuttings', 'NaCRRI', 8000, '50 stakes', '1612257999756-2d43c78397ee', 'CMD Resistant', 'CMD and CBSD resistant. Certified planting material.'),
  S('seeds', 'Robusta Coffee Seedlings', 'UCDA Nurseries', 3500, 'seedling', '1447933601403-0c6688de566e', 'Certified', 'Clonal CWD-resistant Robusta. Ready to plant at 6 months.'),
  S('seeds', 'Hass Avocado Grafted Seedlings', 'Green Gold', 25000, 'plant', '1601039641847-7857b994d704', 'Export Grade', 'Grafted on local rootstock. Fruiting starts 3–4 years.'),
  S('fertilizer', 'CAN 26% Nitrogen Fertilizer', 'Yara / Balton', 125000, '50kg bag', '1574316071802-0d684efa7bf5', 'Top-dress', 'Best top-dressing for maize, vegetables & coffee.'),
  S('fertilizer', 'NPK 17:17:17 Basal Fertilizer', 'Yara', 140000, '50kg bag', '1525498128493-380d2990a9c5', 'Planting', 'Balanced fertilizer for planting time. Ideal for maize, beans.'),
  S('fertilizer', 'Organic Compost Fertilizer', 'AgriBridge', 35000, '50kg bag', '1416879591584-be108b5e4b2c', '🌱 Organic', 'Certified composted farmyard manure. Improves soil structure.'),
  S('pesticide', 'Emamectin Benzoate (Proclaim)', 'Syngenta', 28000, '100ml', '1530836369250-ef72a3f5cda8', 'Fall Armyworm', 'Most effective insecticide for Fall Armyworm in maize.'),
  S('pesticide', 'Ridomil Gold MZ 68WP', 'Syngenta', 45000, '100g', '1569989153237-5f5e1b0da3ce', 'Fungicide', 'Controls early and late blight in tomatoes and potatoes.'),
  S('pesticide', 'Mancozeb 80WP', 'Dithane', 18000, '200g', '1586201375761-83865001e31c', 'Broad Spectrum', 'Broad-spectrum fungicide. Controls grey leaf spot, blight, rust.'),
  S('pesticide', 'Neem Oil Extract (Organic)', 'AgriBridge', 22000, '500ml', '1503454537195-1dcabb73ffb9', '🌱 Organic', 'Controls aphids, whitefly, spider mites. Safe for bees.'),
  S('tool', 'Hand Pump Sprayer 16L', 'Solo', 85000, 'unit', '1488590528505-98d2b5aba04b', 'Best Seller', 'Solo backpack sprayer. 16L capacity. 3-year warranty.'),
  S('tool', 'Digital Soil pH Tester', 'Kelway', 120000, 'unit', '1617199824472-f5dc87237f11', 'New', 'Test soil pH in 60 seconds. Know what lime your soil needs.'),
  S('tool', 'Motorized Knapsack Sprayer 20L', 'Jacto', 380000, 'unit', '1570197788417-0e82375c9371', 'Pro Farmer', 'Engine-powered. Covers 2 acres/hour. 20L tank.'),
  S('animal_supply', 'Buparvaquone (Butalex) ECF Treatment', 'MSD Animal Health', 85000, '20ml vial', '1530836369250-ef72a3f5cda8', '💊 ECF Treatment', 'Most effective treatment for East Coast Fever in cattle. Administer IM within first 4 days.'),
  S('animal_supply', 'FMD Vaccine (Polyvalent)', 'MAAIF / NAPH', 15000, 'dose/10ml', '1525498128493-380d2990a9c5', '💉 FMD Vaccine', 'Government-approved Foot & Mouth Disease vaccine. Biannual administration.'),
  S('animal_supply', 'Newcastle Lasota Vaccine', 'NAPH Uganda', 8000, '100 doses', '1548550023-2bdb3c5beed7', '💉 NCD Vaccine', 'Day-old chick and booster dose. Cold-chain maintained. MAAIF approved.'),
  S('animal_supply', 'Amitraz Tick Dip (Triatix)', 'Boehringer', 45000, '1L conc.', '1530836369250-ef72a3f5cda8', 'Tick Control', 'Controls ticks, mites, and mange. Dilute 1L:400L water for cattle dipping.'),
  S('animal_supply', 'Oxytetracycline LA 200mg', 'Norbrook', 38000, '100ml vial', '1617199824472-f5dc87237f11', 'Antibiotic', 'Long-acting broad-spectrum antibiotic. Effective for respiratory, skin, and soft tissue infections.'),
  S('animal_supply', 'Albendazole Dewormer (Cattle)', 'Elanco', 22000, '1L bottle', '1416879591584-be108b5e4b2c', 'Dewormer', 'Oral drench for roundworm, tapeworm, and liver fluke in cattle and goats.'),
  S('animal_supply', 'Poultry Starter Feed (Broiler)', 'UGACHICK', 95000, '50kg bag', '1548550023-2bdb3c5beed7', '🌾 Starter Feed', 'High-protein (22%) broiler starter. Optimal growth 0–3 weeks. Medicated.'),
  S('animal_supply', 'Fish Feed (Tilapia Pellets)', 'FICA Uganda', 85000, '25kg bag', '1625246174804-de40b2fae23d', '🐟 Fish Feed', '35% protein floating pellets. Optimal growth for Nile tilapia in ponds and cages.'),
];

/** Live catalogue (supplier_products), falling back to the built-in list when empty/offline. */
export async function getSupplyItems(): Promise<SupplyItem[]> {
  try {
    const { data, error } = await supabase
      .from('supplier_products')
      .select('id,category,name,brand,price,unit,badge,description,image_id,image_url,in_stock,stock_qty,supplier_name,supplier_id')
      .order('category', { ascending: true })
      .limit(300);
    if (!error && Array.isArray(data) && data.length) {
      return data.filter((r: any) => r.in_stock !== false).map((r: any) => ({
        id: r.id, cat: r.category, name: r.name, brand: r.brand || '', price: Number(r.price) || 0, unit: r.unit,
        img: r.image_url || r.image_id || '', badge: r.badge, desc: r.description || '', stock: r.stock_qty, supplier: r.supplier_name, sid: r.supplier_id || '',
      }));
    }
  } catch {}
  return SUPPLY_FALLBACK;
}

export const supplyImg = (img?: string, w = 400, h = 180) =>
  !img ? '' : String(img).indexOf('http') === 0 ? String(img) : `https://images.unsplash.com/photo-${img}?auto=format&fit=crop&w=${w}&h=${h}&q=75`;

export const SUPPLY_LABEL: Record<string, string> = { seeds: '🌱 Seeds', fertilizer: '🧪 Fertilizer', pesticide: '🐛 Pesticide', tool: '🔧 Tool', animal_supply: '🐾 Animal Care' };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
/** Cart line like the website's addToBasket(..., 'supply', sellerId). */
export const supplyLine = (i: SupplyItem) => ({
  id: i.id || 'supply-' + encodeURIComponent(i.name),
  name: i.name, price: i.price, qty: 1, unit: i.unit || 'unit',
  farmerId: i.sid && UUID.test(i.sid) ? i.sid : undefined,
  category: 'supply' as const,
});
