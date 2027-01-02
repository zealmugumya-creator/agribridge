import React from 'react';
import { ActivityIndicator, Text, TextInput, View } from 'react-native';
import { NavigationContainer, DarkTheme } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import { I18nProvider, useI18n } from './src/i18n';
import { useFonts } from 'expo-font';
import { Syne_700Bold, Syne_800ExtraBold } from '@expo-google-fonts/syne';
import { PlusJakartaSans_400Regular, PlusJakartaSans_500Medium, PlusJakartaSans_600SemiBold, PlusJakartaSans_700Bold, PlusJakartaSans_800ExtraBold } from '@expo-google-fonts/plus-jakarta-sans';
import { AppHeader, Floating, Ticker } from './src/chrome';
import { GuestProvider, useGuest } from './src/guest';
import FarmerHomeScreen from './src/screens/FarmerHomeScreen';
import FarmerEarningsScreen from './src/screens/FarmerEarningsScreen';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { createNavigationContainerRef } from '@react-navigation/native';
import TrackScreen from './src/screens/TrackScreen';
import ReceiptScreen from './src/screens/ReceiptScreen';
import AlertsScreen from './src/screens/AlertsScreen';
import JobsScreen from './src/screens/JobsScreen';
import MyDeliveriesScreen from './src/screens/MyDeliveriesScreen';
import SupplierScreen from './src/screens/SupplierScreen';
import AddProductScreen from './src/screens/AddProductScreen';
import EditListingScreen from './src/screens/EditListingScreen';
import EditProductScreen from './src/screens/EditProductScreen';
import EarningsScreen from './src/screens/EarningsScreen';
import { AuthProvider, useAuth } from './src/auth';
import { CartProvider, useCart } from './src/cart';
import LoginScreen from './src/screens/LoginScreen';
import HomeScreen from './src/screens/HomeScreen';
import MarketScreen from './src/screens/MarketScreen';
import PricesScreen from './src/screens/PricesScreen';
import MoreScreen from './src/screens/MoreScreen';
import AnimalsScreen from './src/screens/AnimalsScreen';
import AnimalDetailScreen from './src/screens/AnimalDetailScreen';
import SupplyScreen from './src/screens/SupplyScreen';
import SupplyDetailScreen from './src/screens/SupplyDetailScreen';
import CropsScreen from './src/screens/CropsScreen';
import DoctorScreen from './src/screens/DoctorScreen';
import LearnScreen from './src/screens/LearnScreen';
import CommunityScreen from './src/screens/CommunityScreen';
import FinanceScreen from './src/screens/FinanceScreen';
import B2BScreen from './src/screens/B2BScreen';
import ColdChainScreen from './src/screens/ColdChainScreen';
import ExportScreen from './src/screens/ExportScreen';
import UssdScreen from './src/screens/UssdScreen';
import AboutScreen from './src/screens/AboutScreen';
import ContactScreen from './src/screens/ContactScreen';
import BottomBar from './src/BottomBar';
import DetailScreen from './src/screens/DetailScreen';
import CartScreen from './src/screens/CartScreen';
import CheckoutScreen from './src/screens/CheckoutScreen';
import PayWaitScreen from './src/screens/PayWaitScreen';
import PayRetryScreen from './src/screens/PayRetryScreen';
import OrdersScreen from './src/screens/OrdersScreen';
import SignUpScreen from './src/screens/SignUpScreen';
import SellScreen from './src/screens/SellScreen';
import ReceivedScreen from './src/screens/ReceivedScreen';
import AddListingScreen from './src/screens/AddListingScreen';
import AccountScreen from './src/screens/AccountScreen';
import { DARK, GREEN, BG, CARD, BORDER, MUTED, TEXT } from './src/config';

// Keep text readable but stop a large system font size from blowing up the layout.
(Text as any).defaultProps = { ...((Text as any).defaultProps || {}), maxFontSizeMultiplier: 1.1 };
(TextInput as any).defaultProps = { ...((TextInput as any).defaultProps || {}), maxFontSizeMultiplier: 1.1 };


const THEME = { ...DarkTheme, colors: { ...DarkTheme.colors, background: BG, card: DARK, text: TEXT, border: BORDER, primary: GREEN } };
const ICON: Record<string, string> = { Market: '🏠', Cart: '🛒', Orders: '📦', Sell: '🌾', Received: '📥', Jobs: '🚚', MyDeliveries: '📍', Earnings: '💰', Products: '🧰', Account: '👤' };
const tabIcon = ({ route }: any) => ({ focused }: any) => <Text style={{ fontSize: 20, opacity: focused ? 1 : 0.6 }}>{ICON[route.name] || '•'}</Text>;

const Stack = createNativeStackNavigator();
const navRef = createNavigationContainerRef<any>();
const chromeHeader = ({ navigation, back }: any) => <View><AppHeader navigation={navigation} back={back} /><Ticker /></View>;
const Tab = createBottomTabNavigator();

function Tabs() {
  const { lines } = useCart();
  const { role } = useAuth();
  const farmer = role === 'farmer';
  const { t } = useI18n();
  return (
    <Tab.Navigator tabBar={(p: any) => <BottomBar {...p} />} screenOptions={{ headerShown: true, header: chromeHeader }}>
      <Tab.Screen name="Home" component={farmer ? FarmerHomeScreen : HomeScreen} />
      <Tab.Screen name="Market" component={MarketScreen} />
      <Tab.Screen name="Prices" component={PricesScreen} />
      <Tab.Screen name="More" component={MoreScreen} />
      {/* Reached from More / Home; the bottom bar only shows the four above */}
      <Tab.Screen name="Cart" component={CartScreen} options={{ headerShown: true, title: t('cart') }} />
      <Tab.Screen name="Orders" component={OrdersScreen} options={{ headerShown: true, title: t('orders') }} />
      {farmer && <Tab.Screen name="FarmerEarnings" component={FarmerEarningsScreen} />}
      {farmer && <Tab.Screen name="Sell" component={SellScreen} />}
      {farmer && <Tab.Screen name="Received" component={ReceivedScreen} />}
      {role === 'transporter' && <Tab.Screen name="Jobs" component={JobsScreen} options={{ headerShown: true }} />}
      {role === 'transporter' && <Tab.Screen name="MyDeliveries" component={MyDeliveriesScreen} options={{ headerShown: true, title: 'My deliveries' }} />}
      {role === 'transporter' && <Tab.Screen name="Earnings" component={EarningsScreen} options={{ headerShown: true }} />}
      {role === 'supplier' && <Tab.Screen name="Products" component={SupplierScreen} options={{ headerShown: true, title: 'My products' }} />}
      <Tab.Screen name="Account" component={AccountScreen} options={{ headerShown: true, title: t('account') }} />
    </Tab.Navigator>
  );
}

function Root() {
  const { session, loading } = useAuth();
  const { guest } = useGuest();
  if (loading) return <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: BG }}><ActivityIndicator size="large" color={GREEN} /></View>;
  return (
    <Stack.Navigator screenOptions={{ header: chromeHeader, contentStyle: { backgroundColor: BG } }}>
      {session || guest ? (
        <>
          <Stack.Screen name="Tabs" component={Tabs} options={{ headerShown: false }} />
          <Stack.Screen name="Detail" component={DetailScreen} options={{ title: 'Produce' }} />
          <Stack.Screen name="Animals" component={AnimalsScreen} options={{ title: '🐄 Animals' }} />
          <Stack.Screen name="AnimalDetail" component={AnimalDetailScreen} options={{ title: 'Animal' }} />
          <Stack.Screen name="Supply" component={SupplyScreen} options={{ title: 'Supply' }} />
          <Stack.Screen name="SupplyDetail" component={SupplyDetailScreen} options={{ title: 'Product' }} />
          <Stack.Screen name="Crops" component={CropsScreen} options={{ title: 'Crops' }} />
          <Stack.Screen name="Doctor" component={DoctorScreen} options={{ title: 'AI Doctor' }} />
          <Stack.Screen name="Learn" component={LearnScreen} options={{ title: 'Learn' }} />
          <Stack.Screen name="Community" component={CommunityScreen} options={{ title: 'Community' }} />
          <Stack.Screen name="Finance" component={FinanceScreen} options={{ title: 'Finance' }} />
          <Stack.Screen name="B2B" component={B2BScreen} options={{ title: 'B2B Portal' }} />
          <Stack.Screen name="ColdChain" component={ColdChainScreen} options={{ title: 'Cold Chain' }} />
          <Stack.Screen name="Export" component={ExportScreen} options={{ title: 'Export' }} />
          <Stack.Screen name="Ussd" component={UssdScreen} options={{ title: 'USSD' }} />
          <Stack.Screen name="About" component={AboutScreen} options={{ title: 'About' }} />
          <Stack.Screen name="Contact" component={ContactScreen} options={{ title: 'Contact' }} />
          <Stack.Screen name="Checkout" component={CheckoutScreen} />
 <Stack.Screen name="EditListing" component={EditListingScreen} options={{ title: 'Edit produce' }} />
          <Stack.Screen name="EditProduct" component={EditProductScreen} options={{ title: 'Edit product' }} />
          <Stack.Screen name="Track" component={TrackScreen} options={{ title: 'Track order' }} />
          <Stack.Screen name="Receipt" component={ReceiptScreen} />
          <Stack.Screen name="Alerts" component={AlertsScreen} options={{ title: 'Notifications' }} />
          <Stack.Screen name="AddProduct" component={AddProductScreen} options={{ title: 'Add product' }} />
          <Stack.Screen name="AddListing" component={AddListingScreen} options={{ title: 'Add produce' }} />
          <Stack.Screen name="PayWait" component={PayWaitScreen} options={{ title: 'Payment', headerBackVisible: false }} />
          <Stack.Screen name="PayRetry" component={PayRetryScreen} options={{ title: 'Pay for order' }} />
          {!session && <Stack.Screen name="Login" component={LoginScreen} options={{ headerShown: false }} />}
          {!session && <Stack.Screen name="SignUp" component={SignUpScreen} options={{ title: 'Create account' }} />}
        </>
      ) : (
        <>
          <Stack.Screen name="Login" component={LoginScreen} options={{ headerShown: false }} />
          <Stack.Screen name="SignUp" component={SignUpScreen} options={{ title: 'Create account' }} />
        </>
      )}
    </Stack.Navigator>
  );
}

function FloatingHost() {
  const { session } = useAuth();
  const { guest } = useGuest();
  const insets = useSafeAreaInsets();
  if (!session && !guest) return null;
  return <Floating bottom={insets.bottom + 92} navigate={(n) => { if (!navRef.isReady()) return; if (n === 'Cart') navRef.navigate('Tabs', { screen: 'Cart' }); else navRef.navigate(n as never); }} />;
}

export default function App() {
  const [fontsReady] = useFonts({ Syne_700Bold, Syne_800ExtraBold, PlusJakartaSans_400Regular, PlusJakartaSans_500Medium, PlusJakartaSans_600SemiBold, PlusJakartaSans_700Bold, PlusJakartaSans_800ExtraBold });
  if (!fontsReady) return <View style={{ flex: 1, backgroundColor: BG }} />;
  return (
    <SafeAreaProvider>
      <I18nProvider><AuthProvider><GuestProvider>
        <CartProvider>
          <NavigationContainer theme={THEME} ref={navRef}>
            <StatusBar style="light" />
            <Root />
            <FloatingHost />
          </NavigationContainer>
        </CartProvider>
      </GuestProvider></AuthProvider></I18nProvider>
    </SafeAreaProvider>
  );
}
