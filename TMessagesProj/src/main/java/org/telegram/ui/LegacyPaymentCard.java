package org.telegram.ui;

interface LegacyPaymentCard {
    String getNumber();
    Integer getExpMonth();
    Integer getExpYear();
    String getCVC();
    String getBrand();
    String getLast4();
    boolean validateNumber();
    boolean validateExpMonth();
    boolean validateExpYear();
    boolean validateExpiryDate();
    boolean validateCVC();
}
