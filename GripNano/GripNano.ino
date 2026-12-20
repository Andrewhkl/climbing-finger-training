const int DT=A2, CLK=A3;
void setup(){
 pinMode(DT,INPUT_PULLUP); pinMode(CLK,OUTPUT);
 digitalWrite(CLK,HIGH); delayMicroseconds(100);digitalWrite(CLK,LOW);
 Serial.begin(115200);
}
void loop(){
 if(digitalRead(DT)) return;
 unsigned long x=0;
 noInterrupts();
 for(byte i=0;i<25;i++){
   digitalWrite(CLK,HIGH);delayMicroseconds(1);
   if(i<24)x=(x<<1)|digitalRead(DT);
   digitalWrite(CLK,LOW);delayMicroseconds(1);
 }
 interrupts();
 if(x&0x800000UL)x|=0xff000000UL;
 Serial.print("G,");Serial.print(millis());Serial.print(',');Serial.println((long)x);
}
