import React from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { NavigationContainer, DarkTheme } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import { I18nProvider, useI18n } from './src/i18n';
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

const THEME = { ...DarkTheme, colors: { ...DarkTheme.colors, background: BG, card: DARK, text: TEXT, border: BORDER, primary: GREEN } };
const ICON: Record<string, string> = { Market: '🏠', Cart: '🛒', Orders: '📦', Sell: '🌾', Received: '📥', Jobs: '🚚', MyDeliveries: '📍', Earnings: '💰', Products: '🧰', Account: '👤' };
const tabIcon = ({ route }: any) => ({ focused }: any) => <Text style={{ fontSize: 20, opacity: focused ? 1 : 0.6 }}>{ICON[route.name] || '•'}</Text>;

const Stack = createNativeStackNavigator();
const Tab = createBottomTabNavigator();

function Tabs() {
  const { lines } = useCart();
  const { role } = useAuth();
  const farmer = role === 'farmer';
  const { t } = useI18n();
  return (
    <Tab.Navigator tabBar={(p: any) => <BottomBar {...p} />} screenOptions={{ headerShown: false, headerStyle: { backgroundColor: DARK }, headerTintColor: TEXT }}>
      <Tab.Screen name="Home" component={HomeScreen} />
      <Tab.Screen name="Market" component={MarketScreen} />
      <Tab.Screen name="Prices" component={PricesScreen} />
      <Tab.Screen name="More" component={MoreScreen} />
      {/* Reached from More / Home; the bottom bar only shows the four above */}
      <Tab.Screen name="Cart" component={CartScreen} options={{ headerShown: true, title: t('cart') }} />
      <Tab.Screen name="Orders" component={OrdersScreen} options={{ headerShown: true, title: t('orders') }} />
      {farmer && <Tab.Screen name="Sell" component={SellScreen} options={{ headerShown: true, title: 'My produce' }} />}
      {farmer && <Tab.Screen name="Received" component={ReceivedScreen} options={{ headerShown: true, title: 'Received' }} />}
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
  if (loading) return <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: BG }}><ActivityIndicator size="large" color={GREEN} /></View>;
  return (
    <Stack.Navigator screenOptions={{ headerStyle: { backgroundColor: DARK }, headerTintColor: TEXT, contentStyle: { backgroundColor: BG } }}>
      {session ? (
        <>
          <Stack.Screen name="Tabs" component={Tabs} options={{ headerShown: false }} />
          <Stack.Screen name="Detail" component={DetailScreen} options={{ title: 'Produce' }} />
          <Stack.Screen name="Animals" component={AnimalsScreen} options={{ title: '🐄 Animals' }} />
          <Stack.Screen name="AnimalDetail" component={AnimalDetailScreen} options={{ title: 'Animal' }} />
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

export default function App() {
  return (
    <SafeAreaProvider>
      <I18nProvider><AuthProvider>
        <CartProvider>
          <NavigationContainer theme={THEME}>
            <StatusBar style="light" />
            <Root />
          </NavigationContainer>
        </CartProvider>
      </AuthProvider></I18nProvider>
    </SafeAreaProvider>
  );
}
