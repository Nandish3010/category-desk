/* Single source of truth for the diagram, the 7 steps and the problem chips. */

export type NodeId = 'brands' | 'meera' | 'beacon' | 'anchor' | 'compass' | 'harbor' | 'rules' | 'shop' | 'dock';
export type Kind = 'phone' | 'handoff' | 'data';

export interface NodeDef { x: number; y: number; w: number; h: number; name: string; role: string; dot: string; agent?: boolean }

export const NODES: Record<NodeId, NodeDef> = {
  brands: { x: 40, y: 20, w: 520, h: 80, name: 'Brands & vendors', role: 'Called on the phone, in their own language', dot: 'ext' },
  meera: { x: 640, y: 20, w: 220, h: 80, name: 'Meera', role: 'Pet care desk manager', dot: 'meera' },
  beacon: { x: 40, y: 250, w: 160, h: 86, name: 'Beacon', role: 'Brand onboarding', dot: 'beacon', agent: true },
  anchor: { x: 260, y: 250, w: 160, h: 86, name: 'Anchor', role: 'Key accounts', dot: 'anchor', agent: true },
  compass: { x: 480, y: 250, w: 160, h: 86, name: 'Compass', role: 'Growth & ads', dot: 'compass', agent: true },
  harbor: { x: 700, y: 250, w: 160, h: 86, name: 'Harbor', role: 'Inward & stock', dot: 'harbor', agent: true },
  rules: { x: 40, y: 500, w: 380, h: 80, name: 'Your data & rules', role: 'Documents, vendor memory, margin floors', dot: 'ext' },
  shop: { x: 480, y: 500, w: 160, h: 80, name: 'Shoppers', role: 'Offers & ad slots', dot: 'ext' },
  dock: { x: 700, y: 500, w: 160, h: 80, name: 'Warehouse', role: 'Dock & PO system', dot: 'ext' },
};

export type EdgeId = 'b_brand' | 'a_brand' | 'c_brand' | 'b_a' | 'a_c' | 'c_h' | 'b_rules' | 'a_rules' | 'c_shop' | 'h_dock' | 'h_meera' | 'c_meera';

export const EDGES: Record<EdgeId, { d: string; kind: Kind; idle: string }> = {
  b_brand: { d: 'M120 250 L120 100', kind: 'phone', idle: 'doc request' },
  a_brand: { d: 'M340 250 L340 100', kind: 'phone', idle: 'REL-487DAA' },
  c_brand: { d: 'M560 250 L560 100', kind: 'phone', idle: 'ad slot' },
  b_a: { d: 'M160 336 C160 420 300 420 300 336', kind: 'handoff', idle: 'brand live' },
  a_c: { d: 'M380 336 C380 420 520 420 520 336', kind: 'handoff', idle: 'growth brief' },
  c_h: { d: 'M600 336 C600 420 740 420 740 336', kind: 'handoff', idle: 'PO-2042' },
  b_rules: { d: 'M100 336 L100 500', kind: 'data', idle: 'mark_doc_promised' },
  a_rules: { d: 'M340 336 L340 500', kind: 'data', idle: 'record_agreement' },
  c_shop: { d: 'M560 336 L560 500', kind: 'data', idle: 'offer' },
  h_dock: { d: 'M820 336 L820 500', kind: 'phone', idle: 'PRM-506A3A' },
  h_meera: { d: 'M800 250 L800 100', kind: 'handoff', idle: 'APR-66327D' },
  c_meera: { d: 'M620 250 C620 180 690 160 690 100', kind: 'handoff', idle: 'APR-8FBCA4' },
};

/* Labels sitting on the three handoff curves, kept from the approved mock. */
export const EDGE_LABELS: { x: number; y: number; t: string; e: EdgeId }[] = [
  { x: 230, y: 408, t: 'hand over', e: 'b_a' },
  { x: 450, y: 408, t: 'brief', e: 'a_c' },
  { x: 670, y: 408, t: 'PO', e: 'c_h' },
];

export type Row = [string, string, 'good' | 'bad' | 'ink'];
export interface Step {
  kicker: string; title: string; line: string;
  who: NodeId[]; ext: NodeId[]; flow: [EdgeId, string][]; status: Partial<Record<NodeId, string>>;
  head: string; tag: string; tagC: 'ok' | 'warn' | 'info'; rows: Row[]; foot: string;
  pair: [string, string, string]; // mobile chip pair: from, to, packet label
}

export const STEPS: Step[] = [
  { kicker: 'Onboard', title: 'Beacon onboards a new brand.', line: 'It phones the applicant, walks the document checklist and chases what is missing. It never approves a brand: it files a recommendation.',
    who: ['beacon'], ext: ['brands', 'rules'], flow: [['b_brand', 'Brand file'], ['b_rules', '']], status: { beacon: 'on call · English' },
    head: 'Munchkin Naturals · documents', tag: 'pending', tagC: 'warn',
    rows: [['GST, NOC, lab report', 'received', 'good'], ['FSSAI renewal receipt', 'promised 20 Dec', 'bad'], ['Meeting', 'booked once it arrives', 'ink']],
    foot: 'mark_doc_promised · set_onboarding_status', pair: ['Beacon', 'Brand', 'Brand file'] },
  { kicker: 'Hand over', title: 'Anchor takes the account and remembers it.', line: 'Beacon hands the live brand to Anchor. Anchor opens every call with the vendor’s history and holds the margin floor.',
    who: ['anchor', 'beacon'], ext: ['brands', 'rules'], flow: [['b_a', 'brand live'], ['a_brand', 'call'], ['a_rules', '']], status: { anchor: 'on call · Hinglish', beacon: 'handed over' },
    head: 'Whiskerly Foods · vendor memory', tag: 'strong', tagC: 'ok',
    rows: [['Relationship health', '89 / 100', 'good'], ['Price match asked', 'margin 18.9%', 'bad'], ['Margin floor', '25%', 'ink'], ['Next step', 'vendor funding task', 'ink']],
    foot: 'get_vendor_memory · create_task', pair: ['Beacon', 'Anchor', 'brand live'] },
  { kicker: 'Plan', title: 'Compass turns ₹5 lakh into a plan.', line: 'Anchor passes the growth brief. Meera asks Compass what to do about Treats falling 12%. The maths runs in Python, not in the model’s head.',
    who: ['compass', 'anchor', 'meera'], ext: [], flow: [['a_c', 'growth brief'], ['c_meera', 'plan']], status: { compass: 'planning', anchor: 'brief sent', meera: 'asked by voice' },
    head: 'growth_plan · Treats · 4 weeks', tag: 'forecast', tagC: 'info',
    rows: [['Put to work', '₹1.73 lakh', 'ink'], ['Held back', '₹3.27 lakh', 'ink'], ['Extra revenue', '₹6.45 lakh', 'good'], ['Covers target', '61% before co-funding', 'ink']],
    foot: 'Plan forecast computed by Python, not results', pair: ['Anchor', 'Compass', 'growth brief'] },
  { kicker: 'Order', title: 'The plan becomes a purchase order.', line: 'Compass raises the PO for the stock the plan needs and hands it to Harbor, who owns inward.',
    who: ['compass', 'harbor'], ext: [], flow: [['c_h', 'PO-2042']], status: { compass: 'PO raised', harbor: 'received PO' },
    head: 'PO-2042 · PawPure Salmon Bites', tag: 'raised', tagC: 'info',
    rows: [['Cartons', '34', 'ink'], ['Units', '408', 'ink'], ['Owner', 'Harbor', 'ink']],
    foot: 'raise_po · create_task', pair: ['Compass', 'Harbor', 'PO-2042'] },
  { kicker: 'Inward', title: 'Harbor catches the shortfall.', line: 'The vendor can send 20 of 34 cartons. Harbor reads it back, does not agree to the gap, and the guardrail sends it to Meera.',
    who: ['harbor', 'meera'], ext: ['dock'], flow: [['h_dock', '20 of 34'], ['h_meera', 'APR-66327D']], status: { harbor: 'read-back done', meera: '1 approval' },
    head: 'APR-66327D · needs Meera', tag: 'guardrail', tagC: 'warn',
    rows: [['Accept on PO-2042', '20 of 34 cartons', 'bad'], ['Rule', 'short shipment > 10%', 'ink'], ['Meera', 'Approve / Reject', 'ink']],
    foot: 'confirm_po_with_vendor · inward.short_shipment_tolerance_pct', pair: ['Harbor', 'Meera', 'APR-66327D'] },
  { kicker: 'Sell', title: 'Stock lands. Compass sells it.', line: 'Compass calls the brand’s marketing team, holds an ad slot, books it on their yes and puts the offer in front of shoppers.',
    who: ['compass'], ext: ['brands', 'shop'], flow: [['c_brand', 'ad slot'], ['c_shop', 'offer']], status: { compass: 'on call · English' },
    head: 'PawPure · ad package', tag: 'booked', tagC: 'ok',
    rows: [['Slot', 'held → booked on yes', 'good'], ['Deal summary', 'emailed to brand', 'ink']],
    foot: 'quote_package · book_slots', pair: ['Compass', 'Shoppers', 'offer'] },
  { kicker: 'Result', title: 'Meera’s week: two taps.', line: 'Four agents did the calls, the follow-ups and the maths. Meera made two decisions. That is the product.',
    who: ['meera'], ext: [], flow: [['h_meera', 'approval'], ['c_meera', 'summary']], status: { meera: '2 decisions' },
    head: 'Meera’s inbox', tag: 'done', tagC: 'ok',
    rows: [['APR-66327D', 'short shipment', 'ink'], ['Whiskerly terms', 'margin below floor', 'ink'], ['Everything else', 'handled', 'good']],
    foot: 'Every ID above comes from a real test call', pair: ['Harbor', 'Meera', 'approval'] },
];

export interface Problem { p: string; route: string; out: string; who: NodeId[]; ext: NodeId[]; flow: [EdgeId, string][]; status: Partial<Record<NodeId, string>> }
export const PROBLEMS: Problem[] = [
  { p: 'A new brand applies with missing papers', route: 'Beacon → brand (phone) → checklist', out: 'Chases the FSSAI receipt, books the meeting only when it lands.',
    who: ['beacon'], ext: ['brands', 'rules'], flow: [['b_brand', 'call'], ['b_rules', 'checklist']], status: { beacon: 'on call' } },
  { p: 'A vendor wants a price match', route: 'Anchor → vendor memory → rules', out: 'Sees 18.9% against a 25% floor, asks for vendor funding instead of agreeing.',
    who: ['anchor'], ext: ['brands', 'rules'], flow: [['a_brand', 'price match'], ['a_rules', '18.9% vs 25%']], status: { anchor: 'on call' } },
  { p: 'A category is down 12%', route: 'Meera → Compass → Python planner', out: '₹1.73 lakh to work, ₹3.27 lakh held, forecast shown with its maths.',
    who: ['compass', 'meera'], ext: [], flow: [['c_meera', 'Treats −12%']], status: { compass: 'planning', meera: 'asked by voice' } },
  { p: 'Stock-out risk on a best seller', route: 'Compass → PO → Harbor', out: 'PO-2042 raised for 34 cartons and handed to inward.',
    who: ['compass', 'harbor'], ext: [], flow: [['c_h', 'PO-2042']], status: { compass: 'PO raised', harbor: 'received PO' } },
  { p: 'The vendor short-ships', route: 'Harbor → vendor (phone) → Meera', out: 'Reads back 20 of 34, logs it, guardrail sends APR-66327D for one tap.',
    who: ['harbor', 'meera'], ext: ['dock'], flow: [['h_dock', '20 of 34'], ['h_meera', 'APR-66327D']], status: { harbor: 'read-back done', meera: '1 approval' } },
  { p: 'A brand should buy ads', route: 'Compass → brand marketing (phone)', out: 'Quotes the package, holds the slot, books it on the call’s yes.',
    who: ['compass'], ext: ['brands', 'shop'], flow: [['c_brand', 'ad slot'], ['c_shop', 'offer']], status: { compass: 'on call · English' } },
];
