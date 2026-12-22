import React from 'react';
import { ActivityIndicator, View } from 'react-native';
import { NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import { AuthProvider, useAuth } from './src/auth';
import { CartProvider, useCart } from './src/cart';
import LoginScreen from './src/screens/LoginScreen';
import HomeScreen from './src/screens/HomeScreen';
import DetailScreen from './src/screens/DetailScreen';
import CartScreen from './src/screens/CartScreen';
import CheckoutScreen from './src/screens/CheckoutScreen';
import PayWaitScreen from './src/screens/PayWaitScreen';
import OrdersScreen from './src/screens/OrdersScreen';
import SignUpScreen from './src/screens/SignUpScreen';
import SellScreen from './src/screens/SellScreen';
import ReceivedScreen from './src/screens/ReceivedScreen';
import AddListingScreen from './src/screens/AddListingScreen';
import AccountScreen from './src/screens/AccountScreen';
import { DARK, GREEN } from './src/config';

const Stack = createNativeStackNavigator();
const Tab = createBottomTabNavigator();

function Tabs() {
  const { lines } = useCart();
  const { role } = useAuth();
  const farmer = role === 'farmer';
  return (
    <Tab.Navigator screenOptions={{ tabBarActiveTintColor: GREEN, headerStyle: { backgroundColor: DARK }, headerTintColor: '#fff' }}>
      <Tab.Screen name="Market" component={HomeScreen} />
      <Tab.Screen name="Cart" component={CartScreen} options={{ tabBarBadge: lines.length || undefined }} />
      <Tab.Screen name="Orders" component={OrdersScreen} />
      {farmer && <Tab.Screen name="Sell" component={SellScreen} options={{ title: 'My produce' }} />}
      {farmer && <Tab.Screen name="Received" component={ReceivedScreen} options={{ title: 'Received' }} />}
      <Tab.Screen name="Account" component={AccountScreen} />
    </Tab.Navigator>
  );
}

function Root() {
  const { session, loading } = useAuth();
  if (loading) return <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}><ActivityIndicator size="large" color={DARK} /></View>;
  return (
    <Stack.Navigator screenOptions={{ headerStyle: { backgroundColor: DARK }, headerTintColor: '#fff' }}>
      {session ? (
        <>
          <Stack.Screen name="Tabs" component={Tabs} options={{ headerShown: false }} />
          <Stack.Screen name="Detail" component={DetailScreen} options={{ title: 'Produce' }} />
          <Stack.Screen name="Checkout" component={CheckoutScreen} />
          <Stack.Screen name="AddListing" component={AddListingScreen} options={{ title: 'Add produce' }} />
          <Stack.Screen name="PayWait" component={PayWaitScreen} options={{ title: 'Payment', headerBackVisible: false }} />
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
      <AuthProvider>
        <CartProvider>
          <NavigationContainer>
            <StatusBar style="light" />
            <Root />
          </NavigationContainer>
        </CartProvider>
      </AuthProvider>
    </SafeAreaProvider>
  );
}
